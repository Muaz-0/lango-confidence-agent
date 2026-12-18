"""Tests for the repair phase (MOCK model, LOCAL protocol objects). No real ASI:One or Agentverse calls."""
import asyncio
import base64
import json
import uuid
from datetime import datetime, timedelta, timezone

import httpx
import pytest

from conftest import EMAIL, EVAL, PERSONA, SCENARIO, Clock, FakeLLM, texts
from lango_agent import llm as llm_mod
from lango_agent.llm import ASI1Client, LLMError
from lango_agent.service import LangoService, calendar_links, local_time, quote_in
from lango_agent.store import Store


def ready(svc, user="u", email=True):
    svc.handle(user, SCENARIO)
    if email:
        svc.handle(user, EMAIL)
    svc.handle(user, "prepare")


# ---------------------------------------------------------------- model output validation
def test_quote_in():
    src = "Hi, I need a date, not a range. Why were we not told earlier?"
    assert quote_in("I need a date, not a range.", src)
    assert quote_in("I need a date … not told earlier", src)
    assert not quote_in("I demand a refund", src) and not quote_in("", src)


def test_persona_drops_invented_quotes(svc, llm):
    llm.overrides["persona"] = json.dumps({**PERSONA, "evidence": [
        {"trait": "direct", "quote": "I need a date, not a range."},
        {"trait": "angry", "quote": "You people are useless."}]})
    ready(svc)
    ev = svc.store.active_mission("u")["persona"]["evidence"]
    assert [e["quote"] for e in ev] == ["I need a date, not a range."]


def test_evaluation_marks_unverified_quotes_and_drops_fake_examples(svc, llm):
    rubric = {k: dict(v) for k, v in EVAL["rubric"].items()}
    rubric["clarity"] = {"score": 2, "evidence": "words the user never said"}
    llm.overrides["evaluate"] = json.dumps({**EVAL, "rubric": rubric, "examples": [
        {"you_said": "maybe in January", "better": "On 15 January", "why": "specific"},
        {"you_said": "an invented sentence", "better": "x", "why": "y"}]})
    ready(svc)
    svc.handle("u", "practice")
    svc.handle("u", "Maybe in January, I think, we will deliver.")
    out = texts(svc.handle("u", "end"))
    ev = svc.store.active_mission("u")["attempts"][0]["evaluation"]
    assert ev["rubric"]["clarity"]["verified"] is False and ev["rubric"]["grammar"]["verified"] is True
    assert "(no exact quote)" in out and "words the user never said" not in out
    assert len(ev["examples"]) == 1 and "invented sentence" not in out


def test_invalid_json_gets_one_repair_attempt(svc, llm):
    svc.handle("u", SCENARIO)
    replies = iter(["Here you go: not json", json.dumps({
        "objective": "o", "summary": "s", "opening": "x", "talking_points": ["a", "b", "c"],
        "questions_to_ask": ["q?"], "questions_they_may_ask": ["w?"], "objections": [{"objection": "o", "answer": "a"}],
        "vocabulary": [{"expression": "e", "use": "u"}], "closing": "c"})])
    real = llm.complete
    llm.complete = lambda system, messages, **k: next(replies) if "preparation package" in system else real(
        system, messages, **k)
    assert "Preparation package" in texts(svc.handle("u", "prepare"))


def test_prep_with_too_few_talking_points_is_rejected(svc, llm):
    svc.handle("u", SCENARIO)
    from conftest import PREP
    llm.overrides["prep"] = json.dumps({**PREP, "talking_points": ["only one"]})
    assert "fewer than three talking points" in texts(svc.handle("u", "prepare"))


def test_prep_receives_inferred_facts_labelled(svc, llm):
    ready(svc, email=False)
    prep_prompt = [c["system"] for c in llm.calls if c["kind"] == "prep"][-1]
    assert '"status": "inferred"' in prep_prompt and "Sarah is frustrated" in prep_prompt


# ---------------------------------------------------------------- intake and routing
def test_tailored_follow_up_questions(svc, llm):
    llm.intake = {"fields": {"topic": "Deadline call"}, "facts": [], "conflicts": [],
                  "next_questions": ["What is the earliest date you can firmly commit to?", "not a question"]}
    out = texts(svc.handle("u", "I need help with a deadline call next week please"))
    assert "What is the conversation about?" not in out and "Who will you be talking to" in out
    assert "earliest date you can firmly commit to?" in out and "not a question" not in out


def test_short_non_commands_and_end_outside_practice_cost_no_model_call(svc, llm):
    ready(svc)
    n = len(llm.calls)
    assert "didn't recognise" in texts(svc.handle("u", "ok thanks"))
    assert "No practice is running" in texts(svc.handle("u", "end"))
    assert len(llm.calls) == n


def test_plain_revise_regenerates_package(svc, llm):
    ready(svc)
    n = sum(1 for c in llm.calls if c["kind"] == "prep")
    assert "Preparation package" in texts(svc.handle("u", "revise"))
    assert sum(1 for c in llm.calls if c["kind"] == "prep") == n + 1


def test_is_slow_flags_long_steps_only(svc):
    svc.handle("u", SCENARIO)
    assert svc.is_slow("u", "prepare") and svc.is_slow("u", "", {"action": "prepare"})
    assert not svc.is_slow("u", "status") and not svc.is_slow("u", "schedule")
    svc.handle("u", "prepare")
    svc.handle("u", "practice")
    assert svc.is_slow("u", "end") and not svc.is_slow("u", "Hello Sarah")


# ---------------------------------------------------------------- roleplay quality
def test_roleplay_style_stance_and_focus_change_between_attempts(svc, llm):
    ready(svc)
    svc.handle("u", "practice")
    svc.handle("u", "We need until 15 January.")
    sys1 = [c["system"] for c in llm.calls if c["kind"] == "roleplay"]
    assert sys1[0] == sys1[-1]  # same character within one attempt
    assert "formal and polite, blunt and to the point, 1-2 sentences" in sys1[0]
    assert "skeptical but professional" in sys1[0]
    svc.handle("u", "end")
    svc.handle("u", "practice")
    sys2 = [c["system"] for c in llm.calls if c["kind"] == "roleplay"][-1]
    assert "short on time" in sys2 and "practice attempt 2" in sys2
    m = svc.store.active_mission("u")
    assert m["sim"]["focus"] != m["attempts"][0]["focus"]


# ---------------------------------------------------------------- reminders
def test_reschedule_replaces_confirmed_set_without_duplicates(svc):
    svc.handle("u", SCENARIO)
    svc.handle("u", "schedule 2026-12-21 10:00 Europe/London")
    svc.handle("u", "confirm reminders")
    svc.handle("u", "schedule 2026-12-22 15:00 Europe/London")
    active = [r for r in svc.store.reminders("u") if r["status"] != "cancelled"]
    assert {r["status"] for r in active} == {"confirmed", "proposed"}  # old set stays until the new one is confirmed
    svc.handle("u", "confirm reminders")
    live = [r for r in svc.store.reminders("u") if r["status"] == "confirmed"]
    assert len(live) == 4 and all(r["scheduled_utc"] > "2026-12-20T13" for r in live)


def test_stale_reminders_expire_and_claim_prevents_double_send(svc):
    svc.handle("u", SCENARIO)
    svc.handle("u", "schedule 2026-12-21 10:00 Europe/London")
    svc.handle("u", "confirm reminders")
    rems = svc.store.reminders("u")
    svc.store.db.execute("UPDATE reminders SET scheduled_utc='2026-12-18T06:00+00:00' WHERE id=?", (rems[0]["id"],))
    svc.store.db.execute("UPDATE reminders SET scheduled_utc='2026-12-18T08:59+00:00' WHERE id=?", (rems[1]["id"],))
    due = svc.store.due_reminders("2026-12-18T09:00+00:00", stale_before_utc="2026-12-18T07:00+00:00")
    assert [r["id"] for r in due] == [rems[1]["id"]]
    assert next(r for r in svc.store.reminders("u") if r["id"] == rems[0]["id"])["delivery"] == "expired"
    assert svc.store.claim_reminder(rems[1]["id"]) is True
    assert svc.store.claim_reminder(rems[1]["id"]) is False


def test_due_reminders_are_shown_in_the_next_reply(llm, db_path):
    clock = Clock()
    svc = LangoService(Store(db_path), llm, clock=clock)
    svc.handle("u", SCENARIO)
    svc.handle("u", "schedule 2026-12-21 10:00 Europe/London")
    svc.handle("u", "confirm reminders")
    clock.now = datetime(2026, 12, 19, 10, 1, tzinfo=timezone.utc)
    r = svc.handle("u", "status")
    assert r[0]["text"].startswith("⏰ **Due practice reminders**") and "Sat 19 Dec, 10:00" in r[0]["text"]
    assert "Due practice reminders" not in texts(svc.handle("u", "status"))  # shown once
    assert [x["delivery"] for x in svc.store.reminders("u")][0] == "shown_in_reply"


def test_calendar_links_and_local_time():
    r = {"scheduled_utc": "2026-12-19T10:00+00:00", "timezone": "Asia/Amman", "purpose": "Practice",
         "points": ["Say the date"]}
    assert local_time(r) == "Sat 19 Dec, 13:00"
    g, o = calendar_links(r, {"fields": {"topic": "Deadline call"}})
    assert g.startswith("https://calendar.google.com/calendar/render?action=TEMPLATE")
    assert "dates=20261219T100000Z%2F20261219T101500Z" in g
    assert o.startswith("https://outlook.live.com/calendar/0/deeplink/compose?") and "startdt=2026-12-19T10" in o


# ---------------------------------------------------------------- ASI:One client
def _resp(status, body):
    return lambda *a, **k: httpx.Response(status, json=body)


def test_reasoning_blocks_are_removed(monkeypatch):
    monkeypatch.setattr(llm_mod.httpx, "post", _resp(200, {"choices": [{"message": {
        "content": "<think>internal notes</think>\nHello Sarah"}, "finish_reason": "stop"}]}))
    assert ASI1Client(api_key="k").complete("s", []) == "Hello Sarah"


def test_cut_off_json_is_reported(monkeypatch):
    monkeypatch.setattr(llm_mod.httpx, "post", _resp(200, {"choices": [{"message": {"content": '{"a": '},
                                                                         "finish_reason": "length"}]}))
    with pytest.raises(LLMError, match="cut off"):
        ASI1Client(api_key="k").complete("s", [], json_mode=True)


def test_unknown_model_message(monkeypatch):
    monkeypatch.setattr(llm_mod.httpx, "post", lambda *a, **k: httpx.Response(404, text="model not found"))
    with pytest.raises(LLMError, match="does not accept the model"):
        ASI1Client(api_key="k", model="nope").complete("s", [])


def test_gateway_error_is_retried_once(monkeypatch):
    calls = []

    def post(*a, **k):
        calls.append(1)
        return httpx.Response(503 if len(calls) == 1 else 200, json={"choices": [{"message": {"content": "ok"}}]})
    monkeypatch.setattr(llm_mod.httpx, "post", post)
    monkeypatch.setattr(llm_mod.time, "sleep", lambda s: None)
    assert ASI1Client(api_key="k").complete("s", []) == "ok" and len(calls) == 2


def test_timeout_message(monkeypatch):
    def post(*a, **k):
        raise httpx.ReadTimeout("slow")
    monkeypatch.setattr(llm_mod.httpx, "post", post)
    with pytest.raises(LLMError, match="did not answer within"):
        ASI1Client(api_key="k", timeout=5).complete("s", [])


def test_settings_are_read_when_client_is_created(monkeypatch):
    monkeypatch.setenv("ASI1_MODEL", "asi1-mini")
    monkeypatch.setenv("ASI1_BASE_URL", "https://example.test/v1/")
    monkeypatch.setenv("ASI1_API_KEY", " key-with-spaces ")
    c = ASI1Client()
    assert (c.model, c.base_url, c.api_key) == ("asi1-mini", "https://example.test/v1", "key-with-spaces")


# ---------------------------------------------------------------- attachments (agent layer)
@pytest.fixture
def agent_mod(tmp_path, monkeypatch):
    import agent as agent_mod
    monkeypatch.setattr(agent_mod, "service", LangoService(Store(str(tmp_path / "a.db")), FakeLLM(), Clock()))
    return agent_mod


def test_text_attachment_is_downloaded_and_used_as_context(agent_mod, monkeypatch):
    class Storage:
        def __init__(self, identity=None, **k):
            assert identity is not None or identity is None

        def download(self, rid):
            return {"mime_type": "text/plain", "contents": base64.b64encode(EMAIL.encode()).decode()}
    monkeypatch.setattr(agent_mod, "ExternalStorage", Storage)
    from uagents_core.contrib.protocols.chat import ChatMessage, Resource, ResourceContent, TextContent
    from test_agent import FakeCtx
    agent_mod.service.handle("u", SCENARIO)
    res = ResourceContent(resource_id=uuid.uuid4(), resource=Resource(uri="x", metadata={"mime_type": "text/plain"}))
    ctx = FakeCtx()
    asyncio.run(agent_mod.on_chat(ctx, "u", ChatMessage(content=[res])))
    assert "Saved your email" in ctx.sent[1][1].content[0].text
    assert agent_mod.service.store.active_mission("u")["context"][0]["kind"] == "email"


def test_unsupported_or_broken_attachments_get_clear_messages(agent_mod, monkeypatch):
    from lango_agent.context_bridge import ContextError
    with pytest.raises(ContextError, match="paste the relevant text"):
        agent_mod.fetch_attachment_text(None, "id", "application/pdf")

    class Broken:
        def __init__(self, **k): pass

        def download(self, rid):
            raise RuntimeError("Download failed: 403")
    monkeypatch.setattr(agent_mod, "ExternalStorage", Broken)
    with pytest.raises(ContextError, match="couldn't open that file"):
        agent_mod.fetch_attachment_text(None, "id", "text/plain")


def test_progress_message_before_slow_steps(agent_mod):
    from uagents_core.contrib.protocols.chat import ChatMessage, TextContent
    from test_agent import FakeCtx
    agent_mod.service.handle("u", SCENARIO)
    ctx = FakeCtx()
    asyncio.run(agent_mod.on_chat(ctx, "u", ChatMessage(content=[TextContent(text="prepare")])))
    assert ctx.sent[1][1].content[0].text.startswith("Working on it")
    assert "Preparation package" in ctx.sent[2][1].content[0].text


def test_failed_transport_marks_reminder_failed(agent_mod):
    from uagents_core.types import DeliveryStatus, MsgStatus
    from test_agent import FakeCtx
    svc = agent_mod.service
    svc.handle("u", SCENARIO)
    svc.handle("u", "schedule 2026-12-21 10:00 Europe/London")
    svc.handle("u", "confirm reminders")
    due = (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat(timespec="minutes")
    svc.store.db.execute("UPDATE reminders SET scheduled_utc=?", (due,))
    ctx = FakeCtx(status=MsgStatus(status=DeliveryStatus.FAILED, detail="no endpoint", destination="u",
                                   endpoint="", session=None))
    asyncio.run(agent_mod.send_due_reminders(ctx))
    assert {r["delivery"] for r in svc.store.reminders("u")} == {"failed"}
