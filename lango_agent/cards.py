"""ASI:One interactive cards (uagents_core card protocol v1), each with a text fallback in the reply text."""
from __future__ import annotations

from uagents_core.contrib.protocols.chat.cards import (
    CtaAction,
    FormCardPayload,
    FormField,
    FormFieldOption,
    ReviewCardPayload,
    ReviewSummaryRow,
)

FIELD_LABELS = {
    "topic": "What is the conversation about?",
    "counterpart": "Who will you talk to? (role or name)",
    "relationship": "What is your relationship with them?",
    "desired_outcome": "What outcome do you want?",
    "situation": "What has happened so far?",
    "concerns": "What worries you most about it?",
    "can_offer": "What can you offer or provide?",
}

COMMON_TZ = ["Europe/London", "Europe/Berlin", "Europe/Paris", "Asia/Amman", "Asia/Dubai", "Asia/Kolkata",
             "America/New_York", "America/Chicago", "America/Los_Angeles", "Asia/Singapore", "Australia/Sydney", "UTC"]


def _short(s: str, n: int = 160) -> str:
    s = " ".join(str(s).split())
    return s if len(s) <= n else s[: n - 1] + "…"


def intake_form(missing: list[str]) -> FormCardPayload:
    return FormCardPayload(
        title="Tell Lango about the conversation",
        fields=[FormField(name=f, kind="text", label=FIELD_LABELS[f], required=False) for f in missing],
        submit_cta=CtaAction(label="Save details", selection={"action": "intake"}, primary=True),
    )


def mission_review(m: dict) -> ReviewCardPayload:
    rows = [ReviewSummaryRow(label=FIELD_LABELS[k].rstrip("?").replace("What is the conversation about", "Topic"),
                             value=_short(m["fields"].get(k) or "not given"))
            for k in FIELD_LABELS if m["fields"].get(k)]
    rows.append(ReviewSummaryRow(label="Context items", value=str(len(m.get("context", [])))))
    return ReviewCardPayload(
        title=f"Mission {m['id']}: ready to prepare",
        summary_rows=rows,
        approve_cta=CtaAction(label="Build my preparation", selection={"action": "prepare"}, primary=True),
        reject_cta=CtaAction(label="I'll add an email or notes first", selection={"action": "add_context"}),
    )


def prep_review(m: dict) -> ReviewCardPayload:
    p = m["prep"]
    return ReviewCardPayload(
        title="Your preparation package",
        summary_rows=[
            ReviewSummaryRow(label="Objective", value=_short(p["objective"])),
            ReviewSummaryRow(label="Opening", value=_short(p["opening"])),
            ReviewSummaryRow(label="Talking points", value=str(len(p["talking_points"]))),
            ReviewSummaryRow(label="Likely objections", value=str(len(p["objections"]))),
        ],
        approve_cta=CtaAction(label="Practice this conversation", selection={"action": "practice"}, primary=True),
        reject_cta=CtaAction(label="Plan my practice schedule", selection={"action": "schedule_form"}),
    )


def end_practice() -> ReviewCardPayload:
    return ReviewCardPayload(
        title="Practice in progress",
        summary_rows=[ReviewSummaryRow(label="Tip", value="Reply naturally. Feedback comes only after you finish.")],
        approve_cta=CtaAction(label="End practice and get feedback", selection={"action": "end"}, primary=True),
    )


def after_evaluation() -> ReviewCardPayload:
    return ReviewCardPayload(
        title="What next?",
        summary_rows=[ReviewSummaryRow(label="Second attempt", value="Same scenario, new questions, same rubric")],
        approve_cta=CtaAction(label="Practice again", selection={"action": "practice"}, primary=True),
        reject_cta=CtaAction(label="Plan my practice schedule", selection={"action": "schedule_form"}),
    )


def schedule_form(tz_default: str | None = None) -> FormCardPayload:
    return FormCardPayload(
        title="When is the conversation?",
        fields=[
            FormField(name="date", kind="text", label="Date (YYYY-MM-DD)", required=True, placeholder="2026-12-19"),
            FormField(name="time", kind="text", label="Time (HH:MM)", required=True, placeholder="10:00"),
            FormField(name="timezone", kind="select", label="Your timezone", required=True,
                      options=[FormFieldOption(value=t, label=t) for t in COMMON_TZ]),
        ],
        submit_cta=CtaAction(label="Propose a schedule", selection={"action": "schedule"}, primary=True),
    )


def schedule_review(rems: list[dict]) -> ReviewCardPayload:
    return ReviewCardPayload(
        title="Proposed practice schedule",
        summary_rows=[ReviewSummaryRow(label=r["local"], value=_short(r["purpose"], 90)) for r in rems],
        approve_cta=CtaAction(label="Confirm reminders", selection={"action": "confirm_reminders"}, primary=True),
        reject_cta=CtaAction(label="Cancel", selection={"action": "cancel_reminders"}),
    )


def speaker_pick(labels: list[str]) -> FormCardPayload:
    return FormCardPayload(
        title="Which speaker is you?",
        fields=[FormField(name="me", kind="select", label="I am", required=True,
                          options=[FormFieldOption(value=l, label=l) for l in labels])],
        submit_cta=CtaAction(label="Compare with my practice", selection={"action": "compare_speaker"}, primary=True),
    )
