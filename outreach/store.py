"""A small JSON-file store for clinics. Swap for a database or the Google Sheet later.

Sample clinics are loaded with dates relative to today, so follow-ups are always due in the demo.
"""

from __future__ import annotations

import json
import re
import threading
from datetime import date, timedelta
from pathlib import Path

from .core import NEW, SENT, find_match

SAMPLE_PATH = Path(__file__).with_name("sample_clinics.json")


class DuplicateClinic(Exception):
    def __init__(self, match: dict, reason: str):
        super().__init__(f"{match['name']} is already in the list ({reason})")
        self.match, self.reason = match, reason


class ClinicStore:
    def __init__(self, path: Path | None = None, today: date | None = None):
        self.path = path  # None keeps everything in memory (tests)
        self._today = today
        self._lock = threading.Lock()
        if path and path.exists():
            self.data = json.loads(path.read_text())
        else:
            self.reset()

    # -- basics ------------------------------------------------------------

    def today(self) -> date:
        return self._today or date.today()

    def reset(self) -> None:
        seed = json.loads(SAMPLE_PATH.read_text())
        t = self.today()
        clinics = []
        for c in seed["clinics"]:
            c = dict(c)
            if isinstance(c.get("last_contacted"), int):
                c["last_contacted"] = (t - timedelta(days=c["last_contacted"])).isoformat()
            c["history"] = [[text, (t - timedelta(days=d)).isoformat()] for text, d in c.get("history", [])]
            c.setdefault("follow_ups_sent", 0)
            c["draft"] = None
            clinics.append(c)
        self.data = {"me": seed["me"], "clinics": clinics}
        self._save()

    def _save(self) -> None:
        if self.path:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps(self.data, indent=1, ensure_ascii=False))

    @property
    def me(self) -> str:
        return self.data["me"]

    def all(self) -> list[dict]:
        return self.data["clinics"]

    def get(self, clinic_id: str) -> dict:
        for c in self.data["clinics"]:
            if c["id"] == clinic_id:
                return c
        raise KeyError(clinic_id)

    # -- actions -----------------------------------------------------------

    def add(self, fields: dict) -> dict:
        """Adds a clinic owned by me, unless someone already has the same organization."""
        with self._lock:
            clinic = {
                "name": fields["name"].strip(), "place": fields.get("place", "").strip(),
                "website": fields.get("website", "").strip(), "contact": fields.get("contact", "").strip(),
                "email": fields.get("email", "").strip(), "notes": fields.get("notes", "").strip(),
                "owner": self.me, "stage": NEW, "found_via": "Added by you", "why": fields.get("notes", "").strip()[:80],
                "follow_ups_sent": 0, "history": [], "draft": None,
            }
            hit = find_match(clinic, [c for c in self.all() if not c.get("dismissed")])
            if hit:
                raise DuplicateClinic(*hit)
            base = re.sub(r"[^a-z0-9]+", "-", clinic["name"].lower()).strip("-") or "clinic"
            ids = {c["id"] for c in self.all()}
            clinic["id"] = base if base not in ids else f"{base}-{len(ids)}"
            self.data["clinics"].insert(0, clinic)
            self._save()
            return clinic

    def save_draft(self, clinic_id: str, draft: dict) -> dict:
        with self._lock:
            c = self.get(clinic_id)
            c["draft"] = draft
            self._save()
            return c

    def send(self, clinic_id: str, subject: str, body: str) -> dict:
        """Records that the reviewed email went out. (The demo doesn't really send email.)"""
        with self._lock:
            c = self.get(clinic_id)
            today = self.today().isoformat()
            if c["stage"] == NEW:
                c["owner"] = self.me
                c["stage"] = SENT
                c["history"].insert(0, ["First email sent", today])
            else:
                c["follow_ups_sent"] = int(c.get("follow_ups_sent") or 0) + 1
                c["history"].insert(0, [f"Follow-up {c['follow_ups_sent']} sent", today])
            c["last_contacted"] = today
            c["last_email"] = {"subject": subject, "body": body}
            c["draft"] = None
            self._save()
            return c

    def dismiss(self, clinic_id: str) -> None:
        with self._lock:
            self.get(clinic_id)["dismissed"] = True
            self._save()
