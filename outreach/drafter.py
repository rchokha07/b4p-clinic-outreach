"""Writes drafts: with Claude when an API key is set, or offline from the template in demo mode."""

from __future__ import annotations

import os
import re

import httpx
from pydantic import BaseModel

from .core import (
    SYSTEM_PROMPT, TEMPLATES, Draft, build_prompt, fill_template, html_to_text, template_values,
)

FALLBACK_BETA = "server-side-fallback-2026-07-01"


class DraftOutput(BaseModel):
    """The JSON shape Claude must return (enforced with structured outputs)."""

    subject: str
    body: str
    personalized_lines: list[str]


class DraftError(Exception):
    """A draft could not be written; the message is safe to show in the UI."""


def load_website_text(clinic: dict, timeout: float = 8.0) -> str:
    """Visible text of the clinic's home page, or '' if it can't be loaded.

    Sample clinics carry a saved snapshot, since their .example sites don't exist.
    """
    if clinic.get("website_snapshot"):
        return clinic["website_snapshot"]
    url = clinic.get("website")
    if not url:
        return ""
    if not re.match(r"^https?://", url, re.I):
        url = "https://" + url
    try:
        res = httpx.get(url, timeout=timeout, follow_redirects=True,
                        headers={"User-Agent": "Mozilla/5.0 (compatible; Clinic-Outreach/1.0)"})
        if res.status_code >= 400:
            return ""
        return html_to_text(res.text)
    except httpx.HTTPError:
        return ""


class ClaudeDrafter:
    """Drafts with the Claude Messages API, using structured outputs so the reply is always valid JSON."""

    source = "claude"

    def __init__(self, settings: dict, client=None):
        import anthropic

        self.settings = settings
        self.client = client or anthropic.Anthropic()  # reads ANTHROPIC_API_KEY
        self._anthropic = anthropic

    def draft(self, clinic: dict, kind: str, website_text: str, previous_email: str | None = None) -> Draft:
        anthropic = self._anthropic
        prompt = build_prompt(clinic, self.settings, kind, website_text, previous_email)
        try:
            response = self.client.beta.messages.parse(
                model=self.settings["model"],
                max_tokens=16000,
                system=SYSTEM_PROMPT,
                output_config={"effort": self.settings["effort"]},
                output_format=DraftOutput,
                # If a safety classifier declines, the API reruns the request on a fallback model it picks.
                betas=[FALLBACK_BETA],
                fallbacks="default",
                messages=[{"role": "user", "content": prompt}],
            )
        except anthropic.AuthenticationError as e:
            raise DraftError("The Claude API key was rejected. Check ANTHROPIC_API_KEY.") from e
        except anthropic.RateLimitError as e:
            raise DraftError("Claude is rate limited right now. Try again in a minute.") from e
        except anthropic.APIStatusError as e:
            raise DraftError(f"Claude API error {e.status_code}. Try again.") from e
        except anthropic.APIConnectionError as e:
            raise DraftError("Couldn't reach the Claude API. Check your connection.") from e

        if response.stop_reason == "refusal":
            raise DraftError("Claude declined to write this draft. Write it by hand.")
        if response.stop_reason == "max_tokens":
            raise DraftError("Claude ran out of room before finishing the draft.")
        out = response.parsed_output
        if out is None or not out.subject.strip() or not out.body.strip():
            raise DraftError("Claude's draft was missing a subject or body.")
        return Draft(out.subject.strip(), out.body.strip(),
                     [line.strip() for line in out.personalized_lines if line.strip()], self.source)


class DemoDrafter:
    """Offline drafter for demos and tests: fills the template and writes the personal
    line from the first sentence of the clinic's website snapshot. No API call."""

    source = "demo"

    def __init__(self, settings: dict):
        self.settings = settings

    def draft(self, clinic: dict, kind: str, website_text: str, previous_email: str | None = None) -> Draft:
        values = template_values(clinic, self.settings)
        t = TEMPLATES[kind]
        subject = fill_template(t["subject"], values)
        body = fill_template(t["body"], values)
        line = self._personal_line(clinic, kind, website_text)
        body = re.sub(r"\[[^\]]+\]", line, body, count=1)
        return Draft(subject, body, [line], self.source)

    @staticmethod
    def _personal_line(clinic: dict, kind: str, website_text: str) -> str:
        if kind == "follow-up":
            name = clinic["name"]
            return {
                "Opened": f"Thanks for taking a look at my last email. We still have free supplies set aside that could help {name}.",
                "Clicked": f"Thanks for looking at what we have. The request link below already has {name}'s details, so it only takes a minute.",
                "Request started": "Thanks for starting a supply request with us. It's saved, so it should only take a minute to finish and submit.",
            }.get(clinic.get("stage"), f"I know inboxes get busy, so I wanted to bring this back up: we still have free supplies set aside for clinics like {name}.")
        first = re.split(r"(?<=[.!?])\s+", (website_text or "").strip())[0] if website_text else ""
        if first.lower().startswith(clinic["name"].lower()):
            rest = first[len(clinic["name"]):].strip().rstrip(".")
            return f"I read that your clinic {rest}, so the everyday supplies we have could help right away."
        return f"We think the everyday supplies we have could help {clinic['name']} right away."


def make_drafter(settings: dict):
    """Claude when ANTHROPIC_API_KEY is set (unless OUTREACH_DEMO=1), otherwise the offline demo drafter."""
    if os.environ.get("ANTHROPIC_API_KEY") and os.environ.get("OUTREACH_DEMO") != "1":
        return ClaudeDrafter(settings)
    return DemoDrafter(settings)
