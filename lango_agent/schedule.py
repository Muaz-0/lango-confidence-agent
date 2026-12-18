"""Deterministic training schedule: fits practice sessions into the time left before the conversation."""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


class ScheduleError(ValueError):
    pass


def parse_event(date_s: str, time_s: str, tz_s: str) -> datetime:
    """'2026-12-19', '10:00', 'Europe/Berlin' -> aware datetime. Raises ScheduleError with a readable message."""
    try:
        tz = ZoneInfo(tz_s.strip())
    except (ZoneInfoNotFoundError, ValueError):
        raise ScheduleError(f"Unknown timezone '{tz_s}'. Use a name like Europe/London or America/New_York.")
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", date_s.strip() or ""):
        raise ScheduleError("Please give the date as YYYY-MM-DD, for example 2026-12-19.")
    m = re.fullmatch(r"(\d{1,2}):(\d{2})\s*(am|pm)?", time_s.strip().lower())
    if not m:
        raise ScheduleError("Please give the time as HH:MM, for example 10:00 or 2:30 pm.")
    h, mi = int(m.group(1)), int(m.group(2))
    if m.group(3):
        if not 1 <= h <= 12:
            raise ScheduleError("With am/pm, the hour must be 1 to 12.")
        h = h % 12 + (12 if m.group(3) == "pm" else 0)
    try:
        return datetime.strptime(date_s.strip(), "%Y-%m-%d").replace(hour=h, minute=mi, tzinfo=tz)
    except ValueError as e:
        raise ScheduleError(f"That date or time does not exist: {e}.")


def _daytime(local: datetime, now: datetime, event: datetime) -> datetime | None:
    """Moves a session out of the night (21:00-08:00) to the evening before or the morning, if still in range."""
    if local.hour >= 21:
        local = local.replace(hour=20, minute=0)
    elif local.hour < 8:
        cand = (local - timedelta(days=1)).replace(hour=20, minute=0)
        local = cand if cand > now else local.replace(hour=8, minute=0)
    return local if now + timedelta(minutes=5) < local < event else None


def build_schedule(event: datetime, now: datetime | None = None, points: list[str] | None = None,
                   questions: list[str] | None = None) -> list[dict]:
    """Returns reminder slots (UTC times) sized to the time available. Never schedules in the past."""
    now = (now or datetime.now(timezone.utc)).astimezone(event.tzinfo)
    if event <= now:
        raise ScheduleError("That time has already passed, so there is nothing to schedule.")
    left = event - now
    pts, qs = (points or [])[:3], (questions or [])[:3]
    plan: list[tuple[datetime, str, list[str]]] = []
    if left > timedelta(hours=50):
        plan.append((event - timedelta(days=2), "Initial preparation: read your plan and refine your key points", pts))
    if left > timedelta(hours=26):
        plan.append((event - timedelta(days=1), "Full practice session with Lango (say 'practice')", qs))
    elif left > timedelta(hours=3):
        plan.append((max(now + timedelta(minutes=30), event - timedelta(hours=12)),
                     "Full practice session with Lango (say 'practice')", qs))
    if left > timedelta(minutes=90):
        plan.append((event - timedelta(hours=1), "Final review: opening, three talking points, closing", pts))
    if left > timedelta(minutes=20):
        plan.append((event - timedelta(minutes=15), "Last look: the questions they are most likely to ask", qs))
    out, seen = [], set()
    for when, purpose, items in plan:
        adj = _daytime(when, now, event) if when.hour < 8 or when.hour >= 21 else (
            when if now + timedelta(minutes=5) < when < event else None)
        if adj is None or adj in seen:
            continue
        seen.add(adj)
        out.append({
            "scheduled_utc": adj.astimezone(timezone.utc).isoformat(timespec="minutes"),
            "local": adj.strftime("%a %d %b, %H:%M"),
            "timezone": str(event.tzinfo),
            "purpose": purpose,
            "points": items,
        })
    return sorted(out, key=lambda r: r["scheduled_utc"])
