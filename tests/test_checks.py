"""The checks are the safety net for AI output, so test that each one catches its failure."""

from outreach.checks import check_draft
from outreach.core import Draft

CLINIC = {"name": "Westland Neighborhood Clinic", "contact": "Angela Ruiz, clinic manager"}
SOURCE = "Westland Neighborhood Clinic offers free care to uninsured adults. Open 2 days a week."
GOOD = Draft(
    "Supplies for Westland Neighborhood Clinic",
    "Hi Angela,\n\nWe donate surplus supplies. Since you see uninsured adults 2 days a week, gloves help.\n\n{{Links}}\n\nBest,\nMaya",
    ["Since you see uninsured adults 2 days a week, gloves help."],
    "test",
)


def failed(draft, kind="first"):
    return {r["name"] for r in check_draft(draft, CLINIC, kind, SOURCE) if not r["ok"]}


def edit(**kw):
    return Draft(**{**GOOD.__dict__, **kw})


def test_good_draft_passes_everything():
    assert failed(GOOD) == set()


def test_catches_made_up_numbers():
    d = edit(body=GOOD.body.replace("gloves help", "we have 500 boxes of gloves"))
    assert "No made-up numbers" in failed(d)


def test_catches_dropped_links():
    assert "Links kept" in failed(edit(body=GOOD.body.replace("{{Links}}", "")))


def test_catches_too_long_follow_up():
    long = edit(body="Hi Angela,\n\n" + "word " * 100 + "\n\n{{Links}}")
    assert "Under 90 words" in failed(long, "follow-up")


def test_catches_unfilled_blanks_and_wrong_greeting():
    d = edit(body=GOOD.body.replace("Hi Angela", "Hi {{Contact name}}"))
    assert {"Every blank filled in", "Greets the right person"} <= failed(d)
    d = edit(body=GOOD.body + "\n[One or two sentences on why these supplies fit them.]")
    assert "Every blank filled in" in failed(d)


def test_catches_personal_line_that_is_not_in_the_body():
    d = edit(personalized_lines=["A sentence the model claimed but did not write."])
    assert "Personal lines are in the email" in failed(d)


def test_catches_markdown_and_missing_clinic_name():
    assert failed(edit(body=GOOD.body.replace("We donate", "**We donate**"))) == {"Plain text"}
    assert failed(edit(subject="Free supplies")) == {"Names the clinic"}


def test_edited_draft_skips_personal_line_check():
    names = {r["name"] for r in check_draft(edit(personalized_lines=None), CLINIC, "first", SOURCE)}
    assert "Personal lines are in the email" not in names
