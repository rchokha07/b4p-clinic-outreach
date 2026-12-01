"""End-to-end flows through the API with an in-memory store and no network."""

from datetime import date
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from outreach.app import create_app
from outreach.core import DEFAULT_SETTINGS
from outreach.drafter import ClaudeDrafter, DemoDrafter, DraftOutput
from outreach.store import ClinicStore

TODAY = date(2026, 12, 1)


@pytest.fixture
def client():
    store = ClinicStore(None, today=TODAY)
    return TestClient(create_app(store=store, drafter=DemoDrafter(DEFAULT_SETTINGS)))


def test_page_and_state(client):
    assert "Clinic Outreach" in client.get("/").text
    s = client.get("/api/state").json()
    assert s["mode"] == "demo"
    assert [c["id"] for c in s["follow_ups"]] == ["saline", "corktown", "mbale"]  # most overdue first
    assert [c["due"]["label"] for c in s["follow_ups"]] == ["4 days overdue", "2 days overdue", "Due today"]
    assert {c["id"] for c in s["suggestions"]} == {"westland", "jackson", "nkhata"}
    assert s["funnel"]["steps"][0]["count"] == 10


def test_first_email_draft_send_and_claim(client):
    d = client.post("/api/clinics/westland/draft").json()
    assert d["kind"] == "first" and d["passed"], d["checks"]
    assert "{{Links}}" in d["body"] and d["personalized_lines"][0] in d["body"]

    sent = client.post("/api/clinics/westland/send", json={"subject": d["subject"], "body": d["body"]}).json()
    assert sent["owner"] == "Maya Okafor" and sent["stage"] == "Sent"
    assert sent["last_contacted"] == "2026-12-01" and sent["history"][0][0] == "First email sent"
    s = client.get("/api/state").json()
    assert "westland" not in {c["id"] for c in s["suggestions"]}
    assert "westland" in {c["id"] for c in s["clinics"]}


def test_follow_up_send_clears_it_from_today(client):
    d = client.post("/api/clinics/saline/draft").json()
    assert d["kind"] == "follow-up" and d["passed"], d["checks"]
    client.post("/api/clinics/saline/send", json={"subject": d["subject"], "body": d["body"]})
    s = client.get("/api/state").json()
    assert "saline" not in {c["id"] for c in s["follow_ups"]}
    saline = next(c for c in s["clinics"] if c["id"] == "saline")
    assert saline["follow_ups_sent"] == 1


def test_edit_reruns_checks(client):
    d = client.post("/api/clinics/westland/draft").json()
    bad = d["body"].replace("{{Links}}", "We have 300 boxes.")
    r = client.post("/api/clinics/westland/check", json={"subject": d["subject"], "body": bad}).json()
    assert not r["passed"]
    assert {c["name"] for c in r["checks"] if not c["ok"]} == {"Links kept", "No made-up numbers"}


def test_add_clinic_blocks_duplicates(client):
    r = client.post("/api/clinics", json={"name": "Hamtramck Family Health Inc."})
    assert r.status_code == 409
    assert r.json()["detail"]["owner"] == "Sam Whitfield"
    r = client.post("/api/clinics", json={"name": "New Name", "email": "someone@pontiachope.example"})
    assert r.status_code == 409 and "same website or email domain" in r.json()["detail"]["message"]

    r = client.post("/api/clinics", json={"name": "Ann Arbor Free Clinic", "email": "hi@aafc.example"})
    assert r.status_code == 201
    assert r.json()["owner"] == "Maya Okafor" and r.json()["stage"] == "New"


def test_dismiss_and_closed_clinics(client):
    assert client.post("/api/clinics/jackson/dismiss").status_code == 204
    assert "jackson" not in {c["id"] for c in client.get("/api/state").json()["suggestions"]}
    assert client.post("/api/clinics/pontiac/draft").status_code == 400
    assert client.post("/api/clinics/nope/draft").status_code == 404


# -- ClaudeDrafter against a fake client: the request we send and how replies are handled --

class FakeMessages:
    def __init__(self, response):
        self.response, self.calls = response, []

    def parse(self, **kwargs):
        self.calls.append(kwargs)
        return self.response


def fake_client(response):
    return SimpleNamespace(beta=SimpleNamespace(messages=FakeMessages(response)))


CLINIC = {"name": "Westland Neighborhood Clinic", "contact": "Angela Ruiz", "stage": "New", "place": "Westland, MI"}


def test_claude_request_shape_and_parsed_draft():
    out = DraftOutput(subject="Hi", body="Hi Angela,\n\nLine.\n\n{{Links}}", personalized_lines=["Line."])
    fc = fake_client(SimpleNamespace(stop_reason="end_turn", parsed_output=out))
    d = ClaudeDrafter(DEFAULT_SETTINGS, client=fc).draft(CLINIC, "first", "site text")
    call = fc.beta.messages.calls[0]
    assert call["model"] == "claude-opus-5-5"
    assert call["output_config"] == {"effort": "low"} and call["output_format"] is DraftOutput
    assert call["fallbacks"] == "default"
    assert "site text" in call["messages"][0]["content"]
    assert d.source == "claude" and d.personalized_lines == ["Line."]


@pytest.mark.parametrize("stop_reason, parsed, message", [
    ("refusal", None, "declined"),
    ("max_tokens", None, "ran out of room"),
    ("end_turn", DraftOutput(subject="", body="x", personalized_lines=[]), "missing a subject"),
])
def test_claude_bad_replies_become_readable_errors(stop_reason, parsed, message):
    from outreach.drafter import DraftError

    fc = fake_client(SimpleNamespace(stop_reason=stop_reason, parsed_output=parsed))
    with pytest.raises(DraftError, match=message):
        ClaudeDrafter(DEFAULT_SETTINGS, client=fc).draft(CLINIC, "first", "")


def test_draft_error_reaches_the_ui_as_502():
    fc = fake_client(SimpleNamespace(stop_reason="refusal", parsed_output=None))
    app = create_app(store=ClinicStore(None, today=TODAY), drafter=ClaudeDrafter(DEFAULT_SETTINGS, client=fc))
    r = TestClient(app).post("/api/clinics/westland/draft")
    assert r.status_code == 502 and "declined" in r.json()["detail"]
