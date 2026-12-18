"""Deterministic modules: schedule, metrics, store state machine, cards (LOCAL, no model)."""
from datetime import datetime, timedelta, timezone

import pytest

from lango_agent import cards, metrics
from lango_agent.schedule import ScheduleError, build_schedule, parse_event
from lango_agent.store import InvalidState, Store
from uagents_core.contrib.protocols.chat.cards import create_card_content, validate_card_payload

NOW = datetime(2026, 12, 18, 9, 0, tzinfo=timezone.utc)


def test_schedule_sizes_to_time_available():
    assert len(build_schedule(parse_event("2026-12-21", "10:00", "Europe/London"), NOW)) == 4
    two_hours = build_schedule(NOW + timedelta(hours=2), NOW)
    assert [s["purpose"].split(":")[0] for s in two_hours] == ["Final review", "Last look"]
    assert build_schedule(NOW + timedelta(minutes=10), NOW) == []
    with pytest.raises(ScheduleError):
        build_schedule(NOW - timedelta(minutes=1), NOW)


def test_schedule_never_in_past_or_at_night():
    event = parse_event("2026-12-20", "08:30", "Asia/Amman")
    for s in build_schedule(event, NOW):
        when = datetime.fromisoformat(s["scheduled_utc"])
        assert NOW < when < event
        local = when.astimezone(event.tzinfo)
        assert 8 <= local.hour < 21 or event - when <= timedelta(minutes=15)


def test_parse_event_formats():
    assert parse_event("2026-12-19", "2:30 pm", "UTC").hour == 14
    assert parse_event("2026-12-19", "12:00 am", "UTC").hour == 0
    with pytest.raises(ScheduleError):
        parse_event("2026-02-30", "10:00", "UTC")


def test_text_metrics_are_transparent_counts():
    m = metrics.text_metrics(["Um, maybe we can, you know, deliver by 15 January?", "Sorry."])
    assert m["answers"] == 2 and m["short_answers"] == 1 and m["questions_asked"] == 1
    assert m["fillers_per_100"] > 0 and m["hedges_per_100"] > 0 and m["apologies"] == 1 and m["specifics"] >= 1
    assert set(m) == set(metrics.METRIC_LABELS)
    assert metrics.text_metrics([])["answers"] == 0


def test_rubric_cleaning_and_compare():
    raw = {"clarity": {"score": 4, "evidence": "q"}, "grammar": {"score": 7}, "structure": {"score": "x"},
           "invented": {"score": 5}}
    r = metrics.clean_rubric(raw)
    assert list(r) == ["clarity"]
    s = metrics.rubric_summary(r)
    assert s["communication"] == 4 and s["language"] is None
    a = {"rubric": {"clarity": {"score": 2}}, "metrics": {"avg_words": 50.0}}
    b = {"rubric": {"clarity": {"score": 4}}, "metrics": {"avg_words": 30.0}}
    rows = metrics.compare(a, b)
    assert rows[0]["change"] == 2 and rows[1]["change"] == -20.0


def test_state_machine_rejects_invalid_transitions(tmp_path):
    st = Store(str(tmp_path / "s.db"))
    m = st.create_mission("u", {"fields": {}})
    with pytest.raises(InvalidState):
        st.save_mission("u", m, "simulating")
    with pytest.raises((InvalidState, KeyError, TypeError)):
        st.save_mission("other-user", m, "ready")


def _mission():
    return {"id": "M-1", "fields": {"topic": "t", "counterpart": "Sarah"}, "context": [],
            "prep": {"objective": "o", "opening": "x" * 300, "talking_points": [1, 2, 3], "objections": []}}


@pytest.mark.parametrize("payload", [
    cards.intake_form(["topic", "counterpart"]), cards.mission_review(_mission()), cards.prep_review(_mission()),
    cards.end_practice(), cards.after_evaluation(), cards.schedule_form(),
    cards.schedule_review([{"local": "Sat 19 Dec, 10:00", "purpose": "p"}]), cards.speaker_pick(["Me", "Sarah"]),
])
def test_cards_validate_against_sdk_schema(payload):
    kind = {"FormCardPayload": "form", "ReviewCardPayload": "review"}[type(payload).__name__]
    validate_card_payload(kind, payload.model_dump(mode="json", exclude_none=True))
    content = create_card_content(payload)
    assert content.metadata  # serialised MetadataContent
