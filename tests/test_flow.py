"""Primary scenario end to end through LangoService.handle (MOCK: FakeLLM)."""
import re

from conftest import EMAIL, SCENARIO, Clock, texts
from lango_agent.service import LangoService
from lango_agent.store import Store

COACHING_WORDS = re.compile(r"\b(feedback|score|rubric|better phrasing|tip:|you should say)\b", re.I)


def test_full_primary_scenario(svc, llm):
    user = "agent1qalice"
    # 1. understand
    r = svc.handle(user, SCENARIO)
    m = svc.store.active_mission(user)
    assert m["id"] in texts(r) and m["status"] == "ready"
    assert r[-1]["card"] is not None  # mission review card
    assert m["facts"][0]["status"] == "confirmed" and m["facts"][1]["status"] == "inferred"

    # 2. context bridge: pasted email
    r = svc.handle(user, EMAIL)
    m = svc.store.active_mission(user)
    assert m["context"][0]["kind"] == "email" and "Saved your email" in texts(r)

    # 3. persona + preparation pack (via card selection)
    r = svc.handle(user, "", {"action": "prepare"})
    m = svc.store.active_mission(user)
    assert m["status"] == "prepared"
    assert m["persona"]["basis"] == "1 context item(s)"
    assert m["persona"]["label"] == "AI-generated simulation profile"
    out = texts(r)
    for part in ["Objective", "Opening", "Three talking points", "Questions to ask", "Questions they may ask",
                 "Likely objections", "Useful expressions", "Closing", "I need a date, not a range."]:
        assert part in out
    assert len(m["prep"]["talking_points"]) == 3  # trimmed deterministically

    # 4. roleplay: in character, no feedback
    r = svc.handle(user, "practice")
    assert "No feedback until you say **end**" in r[0]["text"] and r[0]["card"] is not None
    assert r[1]["text"].startswith("Sarah here")
    for msg in ["Sorry, there were delays on our side.", "Maybe in January, I think, we will deliver."]:
        r = svc.handle(user, msg)
        assert len(r) == 1 and r[0]["card"] is None and not COACHING_WORDS.search(r[0]["text"])
    assert svc.store.active_mission(user)["status"] == "simulating"

    # 5. coach mode only after end
    r = svc.handle(user, "end")
    out = texts(r)
    m = svc.store.active_mission(user)
    assert m["status"] == "evaluated" and len(m["attempts"]) == 1
    assert "Coaching report (attempt 1)" in out and "not a measure of psychological confidence" in out
    assert "Hedging words per 100 words" in out and "First vs latest" not in out
    assert m["attempts"][0]["evaluation"]["metrics"]["answers"] == 2

    # 6. second attempt varies the questions and compares with the same rubric
    svc.handle(user, "", {"action": "practice"})
    roleplay_sys = [c["system"] for c in llm.calls if c["kind"] == "roleplay"][-1]
    assert "practice attempt 2" in roleplay_sys and "Why am I only hearing" in roleplay_sys
    svc.handle(user, "We will deliver on 15 January. You will get a partial release on Friday.")
    r = svc.handle(user, "", {"action": "end"})
    out = texts(r)
    assert "Coaching report (attempt 2)" in out and "First vs latest attempt" in out
    assert "| Concrete details (dates, numbers, times) |" in out

    # 7. schedule -> proposed -> confirm -> due
    r = svc.handle(user, "schedule 2026-12-21 10:00 Europe/London")
    assert "not active until you confirm" in texts(r) and r[0]["card"] is not None
    rems = svc.store.reminders(user)
    assert len(rems) == 4 and {x["status"] for x in rems} == {"proposed"}
    assert all(x["mission_id"] == m["id"] and x["timezone"] == "Europe/London" for x in rems)
    assert svc.store.due_reminders("2030-01-01T00:00+00:00") == []  # proposed are never sent
    out = texts(svc.handle(user, "", {"action": "confirm_reminders"}))
    assert "Confirmed 4 reminder(s)" in out and "calendar.google.com" in out and "outlook.live.com" in out
    assert "has not been verified" in out
    assert len(svc.store.due_reminders("2030-01-01T00:00+00:00")) == 4
    assert "no proposed schedule" in texts(svc.handle(user, "confirm reminders"))

    # edit + cancel one
    rid = rems[0]["id"]
    assert "Moved" in texts(svc.handle(user, f"move reminder {rid} 2026-12-20 11:00"))
    assert "cancelled" in texts(svc.handle(user, f"cancel reminder {rid}")).lower()
    assert next(x for x in svc.store.reminders(user) if x["id"] == rid)["status"] == "cancelled"
    out = texts(svc.handle(user, "reminders"))
    assert "delivery: not sent" in out and "+00:00" not in out  # local time, not raw UTC

    # 8. compare a real transcript
    real = "compare\nMe: Thanks Sarah, the new date is 15 January.\nSarah: Why now? What does it cost us?\n" \
           "Me: No extra cost, and weekly calls."
    out = texts(svc.handle(user, real))
    assert "Real conversation vs practice" in out and "'Me': 'USER'" in out
    real_call = [c for c in llm.calls if c["kind"] == "real"][-1]["messages"][0]["content"]
    assert "USER: Thanks Sarah" in real_call and "OTHER: Why now?" in real_call


def test_missing_details_asks_at_most_two_and_form_fills_them(svc, llm):
    llm.intake = {"fields": {"topic": "Deadline call", "counterpart": "", "relationship": "", "desired_outcome": "",
                             "situation": ""}, "facts": [], "conflicts": ["You said Monday earlier, now Tuesday"]}
    r = svc.handle("u1", "I need help with a deadline call next week please")
    out = texts(r)
    assert out.count("?") >= 2 and "Who will you be talking to" in out and "relationship" in out
    assert "What result do you want" not in out  # only two questions at once
    assert "Please check:" in out and r[0]["card"].fields  # form card for the gaps
    llm.intake = {"fields": {}, "facts": [], "conflicts": []}
    r = svc.handle("u1", "", {"action": "intake", "counterpart": "Sarah", "relationship": "client",
                              "desired_outcome": "new date", "situation": "late"})
    assert svc.store.active_mission("u1")["status"] == "ready" and "Say **prepare**" in texts(r)
    assert sum(1 for c in llm.calls if c["kind"] == "intake") == 1  # form submission needs no model call


def test_persona_without_evidence_is_labelled_and_does_not_call_model(svc, llm):
    svc.handle("u", SCENARIO)
    svc.handle("u", "prepare")
    m = svc.store.active_mission("u")
    assert m["persona"]["basis"] == "description_only" and "unknown" in m["persona"]["note"]
    assert not any(c["kind"] == "persona" for c in llm.calls)


def test_persistence_across_restart_mid_practice(llm, db_path):
    a = LangoService(Store(db_path), llm, clock=Clock())
    a.handle("u", SCENARIO)
    a.handle("u", "prepare")
    a.handle("u", "practice")
    a.handle("u", "Hello Sarah, thanks for your time.")
    b = LangoService(Store(db_path), llm, clock=Clock())  # simulated restart
    m = b.store.active_mission("u")
    assert m["status"] == "simulating" and len(m["sim"]["transcript"]) == 3
    assert "Coaching report" in texts(b.handle("u", "end"))


def test_user_isolation(svc):
    svc.handle("alice", SCENARIO)
    svc.handle("alice", "schedule 2026-12-21 10:00 Europe/London")
    mid = svc.store.active_mission("alice")["id"]
    rid = svc.store.reminders("alice")[0]["id"]
    assert svc.store.active_mission("bob") is None
    assert "couldn't find" in texts(svc.handle("bob", f"switch {mid}"))
    assert svc.store.get_mission("bob", mid) is None
    assert svc.store.set_reminder_status("bob", rid, "cancelled") == 0
    assert svc.store.reminders("bob") == []
    assert svc.store.acknowledge_by_msg("bob", "x") is False


def test_multiple_missions_and_switch(svc):
    svc.handle("u", SCENARIO)
    first = svc.store.active_mission("u")["id"]
    svc.handle("u", "new mission")
    svc.handle("u", "A salary conversation with my manager next week about a raise.")
    second = svc.store.active_mission("u")["id"]
    assert first != second and first in texts(svc.handle("u", "missions"))
    svc.handle("u", f"switch {first.lower()}")
    assert svc.store.active_mission("u")["id"] == first
