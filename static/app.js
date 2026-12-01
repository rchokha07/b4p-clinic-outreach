const $ = s => document.querySelector(s);
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const COLORS = {MO:'#0035A2',JL:'#0F766E',AR:'#7C3AED',SW:'#B45309',LK:'#BE185D',BC:'#15803D'};
const ini = n => (n||'?').split(' ').map(w => w[0]).join('').slice(0,2);
const ava = n => `<span class="ava" style="background:${COLORS[ini(n)]||'#475569'}">${esc(ini(n))}</span>`;
const MONTHS = ['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'];
const fmt = iso => { if (!iso) return ''; const [y,m,d] = iso.split('-').map(Number); return `${MONTHS[m-1]} ${d}`; };
const LINKS = {
  req: id => ['Request supplies (pre-filled for you)', `https://supplies.example/request?clinic=${id}`],
  cat: () => ['See what we have now', 'https://supplies.example/catalog'],
};

let S = null, filt = 'all', cur = null, links = {req:true, cat:true}, ok = false, editing = false, busy = false;

async function api(path, opts = {}) {
  const res = await fetch(path, {headers: {'Content-Type': 'application/json'}, ...opts,
    body: opts.body ? JSON.stringify(opts.body) : undefined});
  const data = res.status === 204 ? null : await res.json().catch(() => null);
  if (!res.ok) { const e = new Error((data && (data.detail?.message || data.detail)) || res.statusText); e.status = res.status; e.data = data; throw e; }
  return data;
}

function badge(c) {
  const s = c.stage;
  const cls = s === 'Request submitted' ? 'b-green' : ['Replied','Request started','New'].includes(s) ? 'b-blue' : '';
  return `<span class="badge ${cls}">${esc(s)}</span>`;
}

async function load() {
  S = await api('/api/state');
  $('#me').textContent = ini(S.me);
  const m = $('#mode');
  m.className = 'mode' + (S.mode === 'demo' ? ' demo' : '');
  m.innerHTML = S.mode === 'claude'
    ? `<svg class="i" style="width:13px;height:13px"><use href="#i-spark"/></svg>Drafts by Claude · ${esc(S.model)}`
    : 'Demo mode · offline drafts';
  m.title = S.mode === 'claude' ? 'Each draft is a live Claude API call' : 'Set ANTHROPIC_API_KEY to draft with Claude';
  render();
}

function render() {
  $('#fucount').textContent = S.follow_ups.length ? `${S.follow_ups.length} of yours` : '';
  $('#fulist').innerHTML = S.follow_ups.map(c => `
    <div class="fu" data-open="${c.id}" style="cursor:pointer"><span class="dot ${c.due.days_overdue ? 'red' : ''}"></span>
      <div class="grow"><div class="t">${esc(c.name)}</div><div class="why">${esc(c.why)} · ${esc(c.place)}</div></div>
      <span class="when ${c.due.days_overdue ? 'red' : ''}">${esc(c.due.label)}</span>
      <button class="btn sm" data-open="${c.id}">Review draft</button></div>`).join('')
    || '<div class="empty small">Nothing due. Nice work.</div>';

  $('#newcount').textContent = S.suggestions.length ? `${S.suggestions.length} nobody has contacted` : '';
  $('#newlist').innerHTML = S.suggestions.map(c => `
    <div class="fu" data-open="${c.id}" style="cursor:pointer"><span class="dot new"></span>
      <div class="grow"><div class="t">${esc(c.name)}</div><div class="why">${esc(c.why || 'Added by you')} · ${esc(c.place)}</div></div>
      <span class="src hide-m">${esc(c.found_via || '')}</span>
      <button class="btn sm" data-open="${c.id}">Review email</button></div>`).join('')
    || '<div class="empty small">No new clinics right now. Use Add clinic to add one.</div>';

  const steps = S.funnel.steps, top = steps[0].count || 1;
  $('#funnel').innerHTML = steps.map(f => `<div class="fs"><div class="n">${f.count}</div><div class="b"><i style="width:${f.count/top*100}%"></i></div><div class="l">${esc(f.label)}</div></div>`).join('');
  const d = S.funnel.biggest_drop;
  $('#fnote').innerHTML = d ? `<b>Biggest drop: ${Math.round(d.lost*100)}% ${esc(d.meaning.split('.')[0])}.</b> ${esc(d.meaning.split('.').slice(1).join('.').trim())}` : '';
  renderRows();
}

function renderRows() {
  const q = $('#q').value.trim().toLowerCase();
  const rows = S.clinics.filter(c => (filt === 'all' || c.owner === S.me) &&
    (!q || [c.name, c.place, c.email, c.website].some(x => (x||'').toLowerCase().includes(q))));
  $('#rows').innerHTML = rows.map(c => `<tr data-id="${c.id}">
    <td><div class="cname">${esc(c.name)}</div><div class="small">${esc(c.place)}</div></td>
    <td class="hide-m"><div class="who">${ava(c.owner)}${esc(c.owner)}</div></td>
    <td>${badge(c)}</td>
    <td class="hide-m small">${fmt(c.last_contacted)}</td></tr>`).join('')
    || `<tr><td colspan="4" class="small">No clinic matches "${esc(q)}". Nobody has contacted it yet, so <a href="#" id="claim">add it</a> before you email.</td></tr>`;
  const w = $('#warn');
  const hit = q.length >= 3 && rows.find(c => c.owner !== S.me);
  w.className = 'warn' + (hit ? ' show' : '');
  if (hit) {
    const since = hit.history.length ? fmt(hit.history[hit.history.length-1][1]) : fmt(hit.last_contacted);
    w.innerHTML = `<svg class="i"><use href="#i-alert"/></svg><span><b>Already contacted.</b> ${esc(hit.owner)} has been talking to ${esc(hit.name)} since ${since}. Check with ${esc(hit.owner.split(' ')[0])} before you email them.</span>`;
  }
}

// ---------------------------------------------------------------- drawer

const byId = id => [...S.follow_ups, ...S.suggestions, ...S.clinics].find(c => c.id === id);

function openDrawer(id) {
  cur = id; ok = false; editing = false;
  const c = byId(id);
  links = {req: true, cat: c.stage !== 'Request started'};
  $('#app').classList.add('open');
  draw();
  if (canDraft(c) && !c.draft) writeDraft();
}
function closeDrawer() { $('#app').classList.remove('open'); cur = null; }

const isWaiting = c => ['Sent','Opened','Clicked','Request started'].includes(c.stage);
const canDraft = c => c.stage === 'New' || (c.owner === S.me && isWaiting(c) && (S.follow_ups.some(f => f.id === c.id) || c.draft));

function linkLines(c, html) {
  const out = [];
  for (const k of ['req','cat']) if (links[k]) {
    const [t, u] = LINKS[k](c.id);
    out.push(html ? `<span class="inlink">${esc(t)}</span>` : `${t}: ${u}`);
  }
  return out.join('\n');
}

function bodyHtml(c) {
  let b = esc(c.draft.body);
  for (const line of c.draft.personalized_lines || []) {
    const e = esc(line);
    if (e && b.includes(e)) b = b.replace(e, `<mark>${e}</mark>`);
  }
  return b.replace(esc('{{Links}}'), linkLines(c, true));
}

function draftSection(c) {
  const first = c.stage === 'New';
  const label = `<div class="lbl">${first ? 'First email, ready to review' : 'Follow-up draft'}</div>`;
  if (busy) return label + `<div class="skel"><div class="small">Claude is reading their website and your notes…</div><i style="width:60%"></i><i></i><i style="width:85%"></i><i style="width:92%"></i><i style="width:40%"></i></div>`;
  if (c.draftError) return label + `<div class="err">${esc(c.draftError)}</div><div class="row" style="margin-top:10px"><button class="btn sm" id="redo">Try again</button></div>`;
  if (!c.draft) {
    if (c.owner === S.me && isWaiting(c)) return `<div class="lbl">Next step</div><div class="note">No follow-up is due yet. <button class="link" id="redo">Draft one now</button></div>`;
    return '';
  }
  const d = c.draft;
  const mail = editing
    ? `<div class="ed"><input id="esubj" value="${esc(d.subject)}"><textarea id="ebody">${esc(d.body)}</textarea>
       <div class="row" style="margin-top:8px"><button class="btn sm pri" id="esave">Save and re-check</button><button class="btn sm" id="ecancel">Cancel</button></div></div>`
    : `<div class="mail"><div class="mh"><div class="small">To ${esc(c.email)}</div><b>${esc(d.subject)}</b></div><div class="mb">${bodyHtml(c)}</div></div>
       <div class="chips">
         <span class="chip ${links.req?'on':''}" data-l="req"><svg class="i" style="width:13px;height:13px"><use href="#i-${links.req?'check':'plus'}"/></svg>Request link</span>
         <span class="chip ${links.cat?'on':''}" data-l="cat"><svg class="i" style="width:13px;height:13px"><use href="#i-${links.cat?'check':'plus'}"/></svg>Catalog link</span>
       </div>
       <div class="small" style="margin-top:10px">${d.personalized_lines ? `Highlighted text was written by ${d.source === 'claude' ? 'Claude' : 'the offline demo drafter'} from ${d.website_loaded ? 'their website and ' : ''}your notes.` : 'You edited this draft.'}
         <button class="link" id="edit">Edit</button> · <button class="link" id="redo">Write it again</button></div>`;
  const failed = d.checks.filter(x => !x.ok).length;
  const checks = `<div class="lbl chkhd"><span>Automatic checks</span><span class="badge ${failed ? 'b-red' : 'b-green'}">${failed ? failed + ' to fix' : 'All passed'}</span></div>
    <ul class="checks">${d.checks.map(x => `<li><svg class="i ${x.ok ? 'ok' : 'bad'}"><use href="#i-${x.ok ? 'check' : 'x'}"/></svg><span>${esc(x.name)}</span><span class="d">${esc(x.detail || '')}</span></li>`).join('')}</ul>`;
  const send = editing ? '' : `
    <div class="confirm ${ok?'on':''}" id="confirm"><span class="cbx"><svg class="i"><use href="#i-check"/></svg></span>I've read this and it's accurate</div>
    <div class="row"><button class="btn pri" id="send" ${ok ? '' : 'disabled'}><svg class="i"><use href="#i-send"/></svg>${first ? 'Send and claim this clinic' : 'Send follow-up'}</button>${first ? '<button class="btn" id="skip">Not a fit</button>' : ''}</div>`;
  return label + mail + checks + send;
}

function draw() {
  const c = byId(cur); if (!c) return;
  const ownerLine = c.owner || 'Not contacted yet';
  const notMine = c.owner && c.owner !== S.me && c.stage !== 'New';
  $('#drawer').innerHTML = `
    <div class="dh"><div><h3>${esc(c.name)}</h3><div class="small">${esc(c.place)}</div></div><button class="x" id="close" aria-label="Close"><svg class="i" style="width:20px;height:20px"><use href="#i-x"/></svg></button></div>
    <div class="db">
      <div class="kv"><span>Stage</span><span>${badge(c)}</span><span>Contact</span><span>${esc(c.contact || '')}</span><span>Email</span><span>${esc(c.email || '')}</span><span>Owner</span><span>${esc(ownerLine)}</span>${c.found_via && c.stage === 'New' ? `<span>Found via</span><span>${esc(c.found_via)}</span>` : ''}</div>
      ${notMine ? `<div class="warn show"><svg class="i"><use href="#i-alert"/></svg><span>${esc(c.owner)} owns this clinic. Check with ${esc(c.owner.split(' ')[0])} before you email them.</span></div>` : ''}
      ${draftSection(c)}
      ${c.notes ? `<div class="lbl">Notes</div><div class="note">${esc(c.notes)}</div>` : ''}
      ${c.history && c.history.length ? `<div class="lbl">History</div><ul class="hist">${c.history.map(h => `<li><span>${esc(h[0])}</span><span>${fmt(h[1])}</span></li>`).join('')}</ul>` : ''}
    </div>`;
}

function patch(id, fields) {
  for (const list of [S.follow_ups, S.suggestions, S.clinics]) for (const c of list) if (c.id === id) Object.assign(c, fields);
}

async function writeDraft() {
  const id = cur; busy = true; patch(id, {draftError: null}); ok = false; editing = false; draw();
  try { const d = await api(`/api/clinics/${id}/draft`, {method: 'POST'}); patch(id, {draft: d}); }
  catch (e) { patch(id, {draftError: e.message}); }
  busy = false; if (cur === id) draw();
}

async function saveEdit() {
  const id = cur;
  const d = await api(`/api/clinics/${id}/check`, {method: 'POST', body: {subject: $('#esubj').value, body: $('#ebody').value}});
  patch(id, {draft: d}); editing = false; ok = false; draw();
}

async function send() {
  const c = byId(cur);
  const body = c.draft.body.replace('{{Links}}', linkLines(c, false));
  await api(`/api/clinics/${c.id}/send`, {method: 'POST', body: {subject: c.draft.subject, body}});
  closeDrawer(); await load();
  toast(c.stage === 'New' ? `Sent. ${c.name} is now yours.` : `Sent. Logged on ${c.name}'s history.`);
}

// ---------------------------------------------------------------- add clinic

function openAdd(prefill = '') {
  cur = null; $('#app').classList.add('open');
  $('#drawer').innerHTML = `
    <div class="dh"><div><h3>Add clinic</h3><div class="small">We check the whole list for the same clinic first.</div></div><button class="x" id="close" aria-label="Close"><svg class="i" style="width:20px;height:20px"><use href="#i-x"/></svg></button></div>
    <form class="db form" id="addform">
      <label>Clinic name</label><input name="name" required minlength="2" value="${esc(prefill)}">
      <label>Location</label><input name="place" placeholder="City, state or country">
      <label>Website</label><input name="website" placeholder="clinic.org">
      <label>Contact</label><input name="contact" placeholder="Name, role">
      <label>Contact email</label><input name="email" type="email">
      <label>Notes for the draft</label><textarea name="notes" placeholder="What they do, what they're short on, how you found them"></textarea>
      <div id="adderr"></div>
      <div class="row" style="margin-top:16px"><button class="btn pri" type="submit"><svg class="i"><use href="#i-plus"/></svg>Add clinic</button></div>
    </form>`;
}

async function submitAdd(form) {
  const body = Object.fromEntries(new FormData(form));
  try {
    const c = await api('/api/clinics', {method: 'POST', body});
    await load(); openDrawer(c.id); toast(`${c.name} added. Writing a first email.`);
  } catch (e) {
    if (e.status === 409) {
      const d = e.data.detail;
      $('#adderr').innerHTML = `<div class="warn show"><svg class="i"><use href="#i-alert"/></svg><span><b>Already in the list.</b> ${esc(d.message)} ${d.owner ? `${esc(d.owner)} owns it (${esc(d.stage)}).` : 'Nobody has contacted it yet.'} <a href="#" data-open="${esc(d.clinic_id)}">Open it</a></span></div>`;
    } else {
      $('#adderr').innerHTML = `<div class="err" style="margin-top:12px">${esc(e.message)}</div>`;
    }
  }
}

function toast(t) { const e = $('#toast'); e.textContent = t; e.classList.add('show'); setTimeout(() => e.classList.remove('show'), 2600); }

document.addEventListener('click', async e => {
  const t = e.target;
  const o = t.closest('[data-open]'); if (o) { e.preventDefault(); e.stopPropagation(); openDrawer(o.dataset.open); return; }
  const r = t.closest('tbody tr[data-id]'); if (r) { openDrawer(r.dataset.id); return; }
  const l = t.closest('[data-l]'); if (l) { links[l.dataset.l] = !links[l.dataset.l]; draw(); return; }
  if (t.closest('#confirm')) { ok = !ok; draw(); return; }
  if (t.closest('#send')) { send().catch(err => toast(err.message)); return; }
  if (t.closest('#redo')) { writeDraft(); return; }
  if (t.closest('#edit')) { editing = true; draw(); return; }
  if (t.closest('#ecancel')) { editing = false; draw(); return; }
  if (t.closest('#esave')) { saveEdit().catch(err => toast(err.message)); return; }
  if (t.closest('#skip')) { await api(`/api/clinics/${cur}/dismiss`, {method: 'POST'}); closeDrawer(); await load(); toast('Removed from new clinics'); return; }
  if (t.closest('#close') || t.id === 'scrim') { closeDrawer(); return; }
  const s = t.closest('#seg button'); if (s) { document.querySelectorAll('#seg button').forEach(b => b.classList.toggle('on', b === s)); filt = s.dataset.f; renderRows(); return; }
  if (t.closest('#add')) { openAdd(); return; }
  if (t.closest('#claim')) { e.preventDefault(); openAdd($('#q').value.trim()); return; }
  if (t.closest('#reset')) { e.preventDefault(); await api('/api/reset', {method: 'POST'}); await load(); toast('Demo data reset'); return; }
}, true);
document.addEventListener('submit', e => { if (e.target.id === 'addform') { e.preventDefault(); submitAdd(e.target); } });
document.addEventListener('keydown', e => { if (e.key === 'Escape') closeDrawer(); });
$('#q').oninput = renderRows;

load().then(() => {
  const h = location.hash.slice(1);
  if (h.startsWith('q=')) { $('#q').value = decodeURIComponent(h.slice(2)); renderRows(); }
  else if (h.startsWith('open=')) openDrawer(h.slice(5));
  else if (h === 'add') openAdd();
});
