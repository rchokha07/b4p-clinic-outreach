"""Automatic checks on every AI draft, before a person reviews it.

The model is told never to invent facts, keep the links and stay short. These checks
verify that instead of trusting it. The same function powers the "Checks" list in the
drawer and the offline eval in evals/run_eval.py.
"""

from __future__ import annotations

import re

from .core import LINKS_PLACEHOLDER, Draft, greeting_name

WORD_LIMITS = {"first": 180, "follow-up": 90}

# Numbers that are fine to appear without being in the input (none, today).
_NUMBER = re.compile(r"\b\d[\d,.]*\b")


def _words(text: str) -> int:
    return len(re.findall(r"\b[\w'’-]+\b", text.replace(LINKS_PLACEHOLDER, "")))


def _numbers(text: str) -> set[str]:
    return {n.rstrip(".,") for n in _NUMBER.findall(text)}


def check_draft(draft: Draft, clinic: dict, kind: str, source_text: str) -> list[dict]:
    """Runs every check. Each result is {'name', 'ok', 'detail'}.

    `source_text` is everything the model was given (template, notes, website text);
    a number in the draft that appears nowhere in it was made up.
    """
    body, subject = draft.body, draft.subject
    results = []

    def add(name: str, ok: bool, detail: str = "") -> None:
        results.append({"name": name, "ok": bool(ok), "detail": detail})

    limit = WORD_LIMITS[kind]
    n = _words(body)
    add(f"Under {limit} words", n <= limit, f"{n} words")

    add("Links kept", LINKS_PLACEHOLDER in body,
        "" if LINKS_PLACEHOLDER in body else "The request and catalog links were dropped")

    invented = sorted(_numbers(subject + "\n" + body) - _numbers(source_text))
    add("No made-up numbers", not invented,
        "" if not invented else "Not in the input: " + ", ".join(invented))

    leftover = re.findall(r"\{\{\s*(?!Links\b)[^}]+\}\}|\[[^\]\n]{12,}\]", body + subject)
    add("Every blank filled in", not leftover, "" if not leftover else "Still in the draft: " + leftover[0])

    greet = greeting_name(clinic.get("contact"))
    first_line = body.strip().splitlines()[0] if body.strip() else ""
    add("Greets the right person", greet.lower() in first_line.lower(), first_line)

    add("Names the clinic", clinic["name"].lower() in (subject + body).lower())

    if draft.personalized_lines is not None:
        missing = [line for line in draft.personalized_lines if line.strip() not in body]
        add("Personal lines are in the email", draft.personalized_lines and not missing,
            "No personal lines" if not draft.personalized_lines else
            ("" if not missing else "Not found word for word: " + missing[0][:60]))

    markdown = re.search(r"\*\*|^#{1,6} |^\s*[-*] ", body, re.M)
    add("Plain text", not markdown)
    return results


def all_passed(results: list[dict]) -> bool:
    return all(r["ok"] for r in results)
