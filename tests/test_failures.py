"""Failure and edge scenarios (MOCK: FakeLLM / mocked HTTP)."""
import httpx
import pytest

from conftest import SCENARIO, texts
from lango_agent import llm as llm_mod
from lango_agent.llm import ASI1Client, LLMError, parse_json
from lango_agent.service import MAX_USER_CHARS, LangoService
from lango_agent.store import InvalidState, Store


def test_missing_api_key_still_saves_and_explains(db_path, monkeypatch):
    monkeypatch.delenv("ASI1_API_KEY", raising=False)
    svc = LangoService(Store(db_path), ASI1Client(api_key=""))
    out = texts(svc.handle("u", SCENARIO))
    assert "ASI1_API_KEY is not set" in out
    m = svc.store.active_mission("u")
    assert m["fields"]["situation"].startswith("I have a client call")
    assert "could not complete" in texts(svc.handle("u", "", {"action": "intake", "counterpart": "Sarah",
                                                                "relationship": "client", "desired_outcome": "date",
                                                                "situation": "late", "topic": "t"}) +
                                         svc.handle("u", "prepare"))


def test_invalid_model_json_and_incomplete_prep(svc, llm):
    svc.handle("u", SCENARIO)
    llm.overrides["prep"] = "Sure! Here is your package."
    assert "did not return JSON" in texts(svc.handle("u", "prepare"))
    llm.overrides["prep"] = '{"objective": "x"}'
    assert "incomplete" in texts(svc.handle("u", "prepare"))
    assert svc.store.active_mission("u")["status"] == "ready"


def test_roleplay_strips_coaching_leaks_and_name_tags(svc, llm):
    svc.handle("u", SCENARIO)
    svc.handle("u", "prepare")
    llm.roleplay_lines = ["Sarah: Fine. What date?\nFeedback: you should be more specific.\n(Tip: use numbers)"]
    r = svc.handle("u", "practice")
    assert r[1]["text"] == "Fine. What date?"


def test_practice_and_end_in_wrong_states(svc):
    svc.handle("u", SCENARIO)
    assert "preparation first" in texts(svc.handle("u", "practice"))
    with pytest.raises(InvalidState):
        svc.end_simulation("u", svc.store.active_mission("u"))


def test_end_without_replying_cancels_cleanly(svc):
    svc.handle("u", SCENARIO)
    svc.handle("u", "prepare")
    svc.handle("u", "practice")
    assert "nothing to evaluate" in texts(svc.handle("u", "end"))
    m = svc.store.active_mission("u")
    assert m["status"] == "prepared" and m["attempts"] == [] and "sim" not in m
    assert len(svc.handle("u", "practice")) == 2  # can start again


def test_evaluation_failure_keeps_attempt_and_retry_works(svc, llm):
    svc.handle("u", SCENARIO)
    svc.handle("u", "prepare")
    svc.handle("u", "practice")
    svc.handle("u", "We need until January.")
    llm.overrides["evaluate"] = '{"rubric": {"clarity": {"score": 9}}}'
    assert "Say **evaluate** to retry" in texts(svc.handle("u", "end"))
    m = svc.store.active_mission("u")
    assert m["status"] == "evaluated" and len(m["attempts"]) == 1
    del llm.overrides["evaluate"]
    assert "Coaching report" in texts(svc.handle("u", "evaluate"))


def test_roleplay_failure_does_not_lose_turn_order(svc, llm):
    svc.handle("u", SCENARIO)
    svc.handle("u", "prepare")
    svc.handle("u", "practice")
    llm.fail = "ASI:One rate limit reached (429). Please try again in a minute."
    assert "429" in texts(svc.handle("u", "Hello"))
    llm.fail = None
    t = svc.store.active_mission("u")["sim"]["transcript"]
    assert [x["role"] for x in t] == ["them"]


def test_long_input_is_capped(svc, llm):
    svc.handle("u", SCENARIO)
    svc.handle("u", "prepare")
    svc.handle("u", "practice")
    svc.handle("u", "x" * 10000)
    t = svc.store.active_mission("u")["sim"]["transcript"]
    assert len(t[1]["text"]) == MAX_USER_CHARS


@pytest.mark.parametrize("cmd,msg", [
    ("schedule 2026-12-01 10:00 Europe/London", "already passed"),
    ("schedule 2026-12-21 10:00 Mars/Base", "Unknown timezone"),
    ("schedule 21/12/2026 10:00 Europe/London", "YYYY-MM-DD"),
    ("schedule 2026-12-21 25:99 Europe/London", "does not exist"),
    ("schedule tomorrow", "Please write"),
])
def test_schedule_errors(svc, cmd, msg):
    svc.handle("u", SCENARIO)
    assert msg in texts(svc.handle("u", cmd))
    assert svc.store.reminders("u") == []


def test_compare_needs_labels_and_asks_which_speaker(svc):
    svc.handle("u", SCENARIO)
    assert "speaker labels" in texts(svc.handle("u", "compare\n" + "we talked about the date and it went ok " * 3))
    r = svc.handle("u", "compare\nAhmad: The date is 15 January.\nSarah: Why so late? I need more detail.")
    assert "Which one is you?" in texts(r) and r[0]["card"] is not None
    out = texts(svc.handle("u", "", {"action": "compare_speaker", "me": "Ahmad"}))
    assert "'Ahmad': 'USER'" in out and "'Sarah': 'OTHER'" in out
    assert "pending_transcript" not in svc.store.active_mission("u")


def test_short_first_message_and_help(svc):
    assert "Describe the conversation" in texts(svc.handle("u", "prepare"))
    assert svc.store.active_mission("u") is None
    assert "Commands" in texts(svc.handle("u", "hello"))


def test_attachment_and_short_context(svc):
    from lango_agent.context_bridge import ContextError, PastedTextConnector, check_attachment
    with pytest.raises(ContextError, match="paste the text"):
        check_attachment("application/pdf")
    with pytest.raises(ContextError):
        PastedTextConnector().load("too short")


def test_parse_json_tolerates_fences():
    assert parse_json('```json\n{"a": 1}\n```') == {"a": 1}
    with pytest.raises(LLMError):
        parse_json("{broken")


@pytest.mark.parametrize("status,body,msg", [
    (401, {}, "rejected the API key"), (429, {}, "rate limit"), (500, {}, "HTTP 500"),
    (200, {"choices": []}, "unexpected response"), (200, {"choices": [{"message": {"content": " "}}]}, "empty"),
])
def test_asi1_client_errors(monkeypatch, status, body, msg):
    monkeypatch.setattr(llm_mod.httpx, "post", lambda *a, **k: httpx.Response(status, json=body))
    with pytest.raises(LLMError, match=msg):
        ASI1Client(api_key="k").complete("s", [{"role": "user", "content": "hi"}])


def test_asi1_client_request_shape(monkeypatch):
    seen = {}

    def fake_post(url, json, headers, timeout):
        seen.update(url=url, json=json, headers=headers)
        return httpx.Response(200, json={"choices": [{"message": {"content": "ok"}}]})
    monkeypatch.setattr(llm_mod.httpx, "post", fake_post)
    assert ASI1Client(api_key="k").complete("sys", [{"role": "user", "content": "hi"}], json_mode=True) == "ok"
    assert seen["url"] == "https://api.asi1.ai/v1/chat/completions"
    assert seen["headers"]["Authorization"] == "Bearer k" and seen["json"]["model"] == "asi1"
    assert seen["json"]["messages"][0]["role"] == "system" and "JSON" in seen["json"]["messages"][0]["content"]


def test_connection_error(monkeypatch):
    def boom(*a, **k):
        raise httpx.ConnectError("no route")
    monkeypatch.setattr(llm_mod.httpx, "post", boom)
    with pytest.raises(LLMError, match="Could not reach"):
        ASI1Client(api_key="k").complete("s", [])
