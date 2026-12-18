"""Shared fixtures. All tests here are MOCK tests: the ASI:One model is replaced by FakeLLM (no network, no key)."""
from __future__ import annotations

import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("AGENT_SEED_PHRASE", "test seed phrase for lango confidence agent unit tests only")

from lango_agent.llm import LLMError  # noqa: E402
from lango_agent.service import LangoService  # noqa: E402
from lango_agent.store import Store  # noqa: E402

NOW = datetime(2026, 12, 18, 9, 0, tzinfo=timezone.utc)

INTAKE_FULL = {
    "fields": {"topic": "Negotiating a new deadline for the delayed Atlas project",
               "counterpart": "Sarah, the client's project director",
               "relationship": "Long-term client, two years",
               "desired_outcome": "Agree a new delivery date of 15 January without losing their trust",
               "situation": "The integration is three weeks late because their API access arrived late",
               "concerns": "She may escalate to my manager", "can_offer": "Weekly status calls and a partial release"},
    "facts": [{"text": "Project is three weeks late", "status": "confirmed"},
              {"text": "Sarah is frustrated", "status": "inferred"}],
    "conflicts": [],
}
PERSONA = {"formality": "formal", "directness": "direct", "response_length": "short", "detail_preference": "high",
           "main_concerns": ["Her own launch date"], "previous_objections": ["Why were we not told earlier?"],
           "important_topics": ["dates"], "likely_questions": ["What exactly will be ready by Friday?"],
           "evidence": [{"trait": "direct", "quote": "I need a date, not a range."}]}
PREP = {"objective": "Agree 15 January", "summary": "Three weeks late due to late API access",
        "opening": "Thanks for making time, Sarah. I want to be upfront about the timeline.",
        "talking_points": ["Cause", "New plan", "What you get this week", "extra"],
        "questions_to_ask": ["What date matters most to you?"],
        "questions_they_may_ask": ["Why were we not told earlier?", "What if it slips again?"],
        "objections": [{"objection": "This is unacceptable", "answer": "I understand. Here is what changes."}],
        "vocabulary": [{"expression": "revised timeline", "use": "when presenting the date"}],
        "closing": "So we agree on 15 January with weekly check-ins."}
RUBRIC = {k: {"score": 3, "evidence": "we will deliver"} for k in
          ["clarity", "structure", "relevance", "position", "objections", "professionalism", "outcome", "grammar",
           "vocabulary", "natural_phrasing"]}
EVAL = {"rubric": RUBRIC, "did_well": ["Clear apology"], "weakened": ["Vague date"],
        "top_improvements": ["Give one date", "Name the cause once", "Close with a next step"],
        "examples": [{"you_said": "maybe in January", "better": "On 15 January", "why": "A date builds trust"}],
        "questions_you_should_have_asked": ["What would make this date work for you?"],
        "exercises": ["Say your opening in under 30 words"], "goal_progress": "Partly: no date agreed yet."}
REAL = {"practiced_vs_asked": [{"question_actually_asked": "Why now?", "was_practiced": False, "note": ""}],
        "prepared_vs_actual": [], "handled_well": ["Gave a date"], "struggled": ["Cost question"],
        "improvements_since_practice": [], "goal_achieved": "partly", "goal_evidence": "She asked for a written plan",
        "next_time": ["Prepare a cost answer"]}


class FakeLLM:
    """Answers by prompt type. `fail` makes every call raise; `overrides` replaces a step's answer."""

    configured = True

    def __init__(self):
        self.calls: list[dict] = []
        self.fail: str | None = None
        self.overrides: dict[str, str] = {}
        self.intake = INTAKE_FULL
        self.roleplay_lines = ["Sarah here. Why am I only hearing about this delay now?",
                               "That is not a date. What exactly can you commit to?",
                               "And if it slips again?"]

    def kind(self, system: str) -> str:
        for key, marker in [("intake", "Extract what the user"), ("persona", "SIMULATION PROFILE"),
                            ("prep", "preparation package"), ("roleplay", "role-playing"),
                            ("evaluate", "just practiced"), ("real", "REAL conversation")]:
            if marker in system:
                return key
        raise AssertionError("unknown prompt")

    def complete(self, system, messages, *, json_mode=False, max_tokens=1200, temperature=0.4):
        k = self.kind(system)
        self.calls.append({"kind": k, "system": system, "messages": messages})
        if self.fail:
            raise LLMError(self.fail)
        if k in self.overrides:
            return self.overrides[k]
        if k == "roleplay":
            n = sum(1 for c in self.calls if c["kind"] == "roleplay")
            return self.roleplay_lines[(n - 1) % len(self.roleplay_lines)]
        return json.dumps({"intake": self.intake, "persona": PERSONA, "prep": PREP, "evaluate": EVAL,
                           "real": REAL}[k])


class Clock:
    def __init__(self, now=NOW):
        self.now = now

    def __call__(self):
        return self.now


@pytest.fixture
def llm():
    return FakeLLM()


@pytest.fixture
def db_path(tmp_path):
    return str(tmp_path / "lango.db")


@pytest.fixture
def svc(llm, db_path):
    return LangoService(Store(db_path), llm, clock=Clock())


def texts(replies) -> str:
    return "\n".join(r["text"] for r in replies)


SCENARIO = ("I have a client call tomorrow with Sarah. Our project is three weeks late and I need to negotiate a new "
            "deadline without losing their trust.")
EMAIL = ("From: Sarah Lee\nSubject: Atlas timeline\n\nHi, I need a date, not a range. Why were we not told earlier? "
         "Our launch depends on this.\nRegards, Sarah")
