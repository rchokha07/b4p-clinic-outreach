"""FastAPI app: the "Clinic Outreach" page plus a small JSON API behind it.

Run:  uvicorn outreach.app:app --reload   then open http://localhost:8000
"""

from __future__ import annotations

import os
from dataclasses import asdict
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .checks import all_passed, check_draft
from .core import (
    CLOSED, DEFAULT_SETTINGS, DROP_MEANING, FOLLOW_UP_REASON, NEW, Draft, build_prompt,
    follow_up_status, funnel,
)
from .drafter import DraftError, load_website_text, make_drafter
from .store import ClinicStore, DuplicateClinic

ROOT = Path(__file__).resolve().parent.parent


class NewClinic(BaseModel):
    name: str = Field(min_length=2)
    place: str = ""
    website: str = ""
    contact: str = ""
    email: str = ""
    notes: str = ""

class EditedDraft(BaseModel):
    subject: str
    body: str



def create_app(store: ClinicStore | None = None, drafter=None, settings: dict | None = None) -> FastAPI:
    settings = {**DEFAULT_SETTINGS, **(settings or {})}
    store = store or ClinicStore(Path(os.environ.get("OUTREACH_DATA", ROOT / "data" / "clinics.json")))
    drafter = drafter or make_drafter(settings)
    app = FastAPI(title="Clinic Outreach")
    app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")

    def get_or_404(clinic_id: str) -> dict:
        try:
            return store.get(clinic_id)
        except KeyError:
            raise HTTPException(404, "No such clinic")

    def kind_for(c: dict) -> str:
        return "first" if c["stage"] == NEW else "follow-up"

    @app.get("/", include_in_schema=False)
    def index():
        return FileResponse(ROOT / "static" / "index.html")

    @app.get("/api/state")
    def state():
        today = store.today()
        clinics = [c for c in store.all() if not c.get("dismissed")]
        follow_ups = []
        for c in clinics:
            if c.get("owner") != store.me:
                continue
            due = follow_up_status(c, today, settings)
            if due:
                follow_ups.append({**c, "due": due, "why": FOLLOW_UP_REASON.get(c["stage"], "")})
        follow_ups.sort(key=lambda c: -c["due"]["days_overdue"])
        f = funnel(clinics)
        drop = f["biggest_drop"]
        if drop:
            drop["meaning"] = DROP_MEANING.get(drop["to"], "")
        return {
            "me": store.me,
            "today": today.isoformat(),
            "mode": drafter.source,
            "model": settings["model"] if drafter.source == "claude" else None,
            "follow_ups": follow_ups,
            "suggestions": [c for c in clinics if c["stage"] == NEW],
            "funnel": f,
            "clinics": [c for c in clinics if c["stage"] != NEW],
        }

    @app.post("/api/clinics", status_code=201)
    def add_clinic(body: NewClinic):
        try:
            return store.add(body.model_dump())
        except DuplicateClinic as d:
            m = d.match
            raise HTTPException(409, {
                "message": f"{m['name']} is already in the list ({d.reason}).",
                "owner": m.get("owner"), "clinic_id": m["id"], "stage": m["stage"],
            })

    @app.post("/api/clinics/{clinic_id}/draft")
    def draft(clinic_id: str):
        c = get_or_404(clinic_id)
        if c["stage"] in CLOSED:
            raise HTTPException(400, "This clinic is closed, so there is nothing to draft.")
        kind = kind_for(c)
        website = load_website_text(c)
        previous = (c.get("last_email") or {}).get("body")
        try:
            d = drafter.draft(c, kind, website, previous)
        except DraftError as e:
            raise HTTPException(502, str(e))
        source_text = build_prompt(c, settings, kind, website, previous)
        checks = check_draft(d, c, kind, source_text)
        result = {**asdict(d), "kind": kind, "checks": checks, "passed": all_passed(checks),
                  "website_loaded": bool(website)}
        store.save_draft(clinic_id, result)
        return result

    @app.post("/api/clinics/{clinic_id}/check")
    def recheck(clinic_id: str, body: EditedDraft):
        """Re-runs the checks after the sender edits the draft."""
        c = get_or_404(clinic_id)
        saved = c.get("draft") or {}
        kind = kind_for(c)
        lines = [l for l in saved.get("personalized_lines", []) if l in body.body]
        # Lines the sender rewrote are theirs now, so only the AI lines still present are highlighted.
        d = Draft(body.subject, body.body, lines or None, saved.get("source", "edited"))
        source_text = build_prompt(c, settings, kind, load_website_text(c), (c.get("last_email") or {}).get("body"))
        checks = check_draft(d, c, kind, source_text)
        result = {**asdict(d), "kind": kind, "checks": checks, "passed": all_passed(checks),
                  "website_loaded": saved.get("website_loaded", True), "edited": True}
        store.save_draft(clinic_id, result)
        return result

    @app.post("/api/clinics/{clinic_id}/send")
    def send(clinic_id: str, body: EditedDraft):
        get_or_404(clinic_id)
        return store.send(clinic_id, body.subject, body.body)

    @app.post("/api/clinics/{clinic_id}/dismiss", status_code=204)
    def dismiss(clinic_id: str):
        get_or_404(clinic_id)
        store.dismiss(clinic_id)

    @app.post("/api/reset", status_code=204)
    def reset():
        store.reset()

    return app


app = create_app()
