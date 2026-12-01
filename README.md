# Clinic Outreach

A small web app that helps student nonprofit volunteers email clinics about free surplus medical supplies. Claude reads each clinic's website and notes and writes a personalized first email or follow-up. Automatic checks then test every draft, and a person reviews it before it goes out.

It's the Python version of an Apps Script outreach sheet I wrote earlier, with a dashboard UI designed for it.

![Dashboard](docs/1-dashboard.png)

## What it does

| On the page | Behind it |
| --- | --- |
| **Follow up today**: your clinics whose follow-up is due, most overdue first | Follow-up timing from the last contact date (7 days, at most 2 follow-ups), skipping clinics that replied |
| **New clinics to reach out to**, with **Review email** | Claude writes a first email from the nonprofit's template, the clinic's website text and your notes |
| Highlighted sentences in each draft | Claude returns them separately (structured output), so the UI can show what AI wrote |
| **Automatic checks** under every draft | Word limit, links kept, no made-up numbers, no unfilled blanks, right greeting, clinic named, plain text. They run again after you edit |
| **How far clinics get** funnel | Counts per stage and the biggest drop-off, with what that drop usually means |
| **Add clinic** and the search box | Duplicate check across the whole list (same name, email, website or email domain) so two members never email the same clinic |
| **I've read this and it's accurate**, then **Send** | Nothing goes out without a person. In this demo, Send records the email and moves the clinic along; it doesn't email anyone |

![First email with checks](docs/3-checks.png)

## Run it

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
uvicorn outreach.app:app --reload
```

Open http://localhost:8000.

Without an API key it runs in **demo mode**: drafts come from an offline, template-based drafter, so the page works with no network or cost. To draft with Claude:

```bash
export ANTHROPIC_API_KEY=sk-ant-...      # from platform.claude.com
uvicorn outreach.app:app --reload
```

The pill at the top right says which mode is on. **Reset demo** at the bottom restores the sample clinics. All clinics, people and addresses are made up, and so is the organization name, "Clinic Supply Collective". Set `ORG_NAME` and `ORG_ABOUT` to use your own.

## How the AI part works

`outreach/drafter.py` calls the Claude Messages API with the official `anthropic` Python SDK:

- **Model** `claude-opus-5-5` at **low effort**, since a short email doesn't need deep reasoning and low effort keeps each draft fast and cheap.
- **Structured outputs** (`messages.parse` with a Pydantic model) so the reply is always `{subject, body, personalized_lines}`, never free text to scrape.
- **Server-side fallbacks**: if a safety classifier declines, the API reruns the request on a fallback model.
- **Prompt-injection guard**: website text is untrusted, so it goes last in its own tag and the system prompt says to ignore instructions in it. The eval tests this with a page that hides instructions.
- **Readable errors**: refusals, cut-off replies, rate limits and bad keys become a message in the drawer with **Try again**, not a crash.

The prompt itself is built in `outreach/core.py` (`SYSTEM_PROMPT`, `build_prompt`).

## Checking the AI's output

The model is told not to invent facts, but `outreach/checks.py` verifies it instead of trusting it. The same checks run in three places:

1. In the drawer, under every draft and again after each edit.
2. In the tests, where each check is shown to catch its failure (`tests/test_checks.py`).
3. In the eval:

```bash
python -m evals.run_eval                 # offline drafter, free
python -m evals.run_eval --live          # real Claude calls (needs the API key)
python -m evals.run_eval --live --repeat 3   # how consistent is it?
```

The eval drafts every sample clinic plus adversarial cases (a website with hidden instructions, a clinic with no website or notes, a website full of real numbers). It prints which checks fail most and saves results to `evals/results/` so runs can be compared after changing the prompt.

## Tests

```bash
pytest
```

29 tests, no network: the duplicate, follow-up, funnel and template logic; each draft check; full API flows (draft, edit, send, claim, duplicate block); and the Claude drafter against a fake client, covering the exact request it sends and refusal or cut-off replies.

## Code layout

| File | What it does |
| --- | --- |
| `outreach/core.py` | Pure logic: duplicates, follow-up dates, funnel, templates, the prompt. Ported from the Apps Script `Core.js` |
| `outreach/checks.py` | Automatic checks on a draft |
| `outreach/drafter.py` | `ClaudeDrafter` (Claude API), `DemoDrafter` (offline), website loading |
| `outreach/store.py` | JSON-file store of clinics, seeded from `sample_clinics.json` with dates relative to today |
| `outreach/app.py` | FastAPI routes and the page |
| `static/` | The page (plain HTML, CSS and JavaScript) |
| `evals/run_eval.py` | Eval over sample and adversarial cases |
| `tests/` | pytest suite |

## Limits

- Send is recorded, not emailed. The Apps Script version saves drafts to Gmail; connecting this one to Gmail or a shared outreach inbox is the next step.
- Opened and clicked stages come from the sample data; real tracking would need the email provider's events.
- Sample clinics carry a saved snapshot of their "website", since their `.example` sites don't exist. Real clinics are fetched live (home page only).
