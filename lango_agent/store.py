"""SQLite persistence. Every query is scoped by `user` (the sender's agent address), so sessions never mix."""
from __future__ import annotations

import json
import sqlite3
import threading
import uuid
from datetime import datetime, timezone
from typing import Any

SCHEMA = """
CREATE TABLE IF NOT EXISTS missions (
  id TEXT PRIMARY KEY,
  user TEXT NOT NULL,
  status TEXT NOT NULL,
  data TEXT NOT NULL,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS missions_user ON missions(user, updated_at);
CREATE TABLE IF NOT EXISTS users (
  user TEXT PRIMARY KEY,
  active_mission TEXT
);
CREATE TABLE IF NOT EXISTS reminders (
  id TEXT PRIMARY KEY,
  mission_id TEXT NOT NULL,
  user TEXT NOT NULL,
  scheduled_utc TEXT NOT NULL,
  timezone TEXT NOT NULL,
  purpose TEXT NOT NULL,
  points TEXT NOT NULL,
  status TEXT NOT NULL,          -- proposed | confirmed | cancelled
  delivery TEXT NOT NULL,        -- not_sent | sending | send_attempted | acknowledged | shown_in_reply | failed | expired
  sent_msg_id TEXT,
  updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS reminders_due ON reminders(status, delivery, scheduled_utc);
"""

# Mission statuses and the transitions allowed between them (deterministic state machine).
TRANSITIONS: dict[str, set[str]] = {
    "intake": {"intake", "ready"},
    "ready": {"ready", "intake", "prepared"},
    "prepared": {"prepared", "simulating", "intake"},
    "simulating": {"simulating", "evaluated", "prepared"},
    "evaluated": {"evaluated", "simulating", "prepared", "intake"},
}


class InvalidState(Exception):
    """An action that the mission's current status does not allow."""


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class Store:
    def __init__(self, path: str = "lango.db"):
        self._lock = threading.RLock()  # one connection shared by worker threads: serialise all access
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)
        self.db.commit()

    # ---- missions ----
    def create_mission(self, user: str, data: dict[str, Any]) -> dict[str, Any]:
        mid = "M-" + uuid.uuid4().hex[:8].upper()
        ts = now_iso()
        with self._lock:
            self.db.execute(
                "INSERT INTO missions VALUES (?,?,?,?,?,?)", (mid, user, "intake", json.dumps(data), ts, ts)
            )
            self.db.execute(
                "INSERT INTO users(user, active_mission) VALUES (?,?) "
                "ON CONFLICT(user) DO UPDATE SET active_mission=excluded.active_mission",
                (user, mid),
            )
            self.db.commit()
        return self.get_mission(user, mid)

    def get_mission(self, user: str, mid: str) -> dict[str, Any] | None:
        with self._lock:
            row = self.db.execute("SELECT * FROM missions WHERE id=? AND user=?", (mid, user)).fetchone()
            if not row:
                return None
            return {"id": row["id"], "user": row["user"], "status": row["status"], **json.loads(row["data"])}

    def save_mission(self, user: str, mission: dict[str, Any], status: str | None = None) -> dict[str, Any]:
        with self._lock:  # check-then-write must be atomic
            current = self.get_mission(user, mission["id"])
            if current is None:
                raise KeyError(mission["id"])
            new_status = status or current["status"]
            if new_status not in TRANSITIONS.get(current["status"], set()):
                raise InvalidState(f"Cannot go from {current['status']} to {new_status}")
            data = {k: v for k, v in mission.items() if k not in ("id", "user", "status")}
            self.db.execute(
                "UPDATE missions SET data=?, status=?, updated_at=? WHERE id=? AND user=?",
                (json.dumps(data), new_status, now_iso(), mission["id"], user),
            )
            self.db.commit()
            mission["status"] = new_status
            return self.get_mission(user, mission["id"])

    def list_missions(self, user: str) -> list[dict[str, Any]]:
        with self._lock:
            rows = self.db.execute(
                "SELECT id FROM missions WHERE user=? ORDER BY updated_at DESC", (user,)
            ).fetchall()
            return [self.get_mission(user, r["id"]) for r in rows]

    def active_mission(self, user: str) -> dict[str, Any] | None:
        with self._lock:
            row = self.db.execute("SELECT active_mission FROM users WHERE user=?", (user,)).fetchone()
            return self.get_mission(user, row["active_mission"]) if row and row["active_mission"] else None

    def set_active(self, user: str, mid: str | None) -> None:
        with self._lock:
            self.db.execute(
                "INSERT INTO users(user, active_mission) VALUES (?,?) "
                "ON CONFLICT(user) DO UPDATE SET active_mission=excluded.active_mission",
                (user, mid),
            )
            self.db.commit()

    # ---- reminders ----
    def replace_reminders(self, user: str, mission_id: str, items: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Drops the mission's unconfirmed proposals and saves a new set as `proposed`."""
        with self._lock:
            self.db.execute(
                "DELETE FROM reminders WHERE user=? AND mission_id=? AND status='proposed'", (user, mission_id)
            )
            for it in items:
                self.db.execute(
                    "INSERT INTO reminders VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                    (
                        "R-" + uuid.uuid4().hex[:8].upper(), mission_id, user, it["scheduled_utc"], it["timezone"],
                        it["purpose"], json.dumps(it["points"]), "proposed", "not_sent", None, now_iso(),
                    ),
                )
            self.db.commit()
        return self.reminders(user, mission_id)

    def reminders(self, user: str, mission_id: str | None = None) -> list[dict[str, Any]]:
        q, args = "SELECT * FROM reminders WHERE user=?", [user]
        if mission_id:
            q += " AND mission_id=?"
            args.append(mission_id)
        with self._lock:
            rows = self.db.execute(q + " ORDER BY scheduled_utc", args).fetchall()
        return [{**dict(r), "points": json.loads(r["points"])} for r in rows]

    def confirm_proposed(self, user: str, mission_id: str) -> int:
        """Confirms the mission's proposed reminders. A confirmed set from an earlier schedule is cancelled, so
        rescheduling never leaves two sets active. Returns how many were confirmed."""
        with self._lock:
            n = self.db.execute("SELECT COUNT(*) FROM reminders WHERE user=? AND mission_id=? AND status='proposed'",
                                (user, mission_id)).fetchone()[0]
            if n:
                self.db.execute("UPDATE reminders SET status='cancelled', updated_at=? WHERE user=? AND mission_id=? "
                                "AND status='confirmed' AND delivery IN ('not_sent','failed')", (now_iso(), user, mission_id))
                self.db.execute("UPDATE reminders SET status='confirmed', updated_at=? WHERE user=? AND mission_id=? "
                                "AND status='proposed'", (now_iso(), user, mission_id))
            self.db.commit()
            return n

    def set_reminder_status(self, user: str, rid: str | None, status: str, mission_id: str | None = None) -> int:
        """Updates one reminder (by id) or all of a mission's non-cancelled reminders. Returns rows changed."""
        with self._lock:
            if rid:
                cur = self.db.execute(
                    "UPDATE reminders SET status=?, updated_at=? WHERE id=? AND user=? AND status!='cancelled'",
                    (status, now_iso(), rid, user),
                )
            else:
                cur = self.db.execute(
                    "UPDATE reminders SET status=?, updated_at=? WHERE mission_id=? AND user=? AND status!='cancelled'",
                    (status, now_iso(), mission_id, user),
                )
            self.db.commit()
            return cur.rowcount

    def update_reminder_time(self, user: str, rid: str, scheduled_utc: str) -> int:
        with self._lock:
            cur = self.db.execute(
                "UPDATE reminders SET scheduled_utc=?, delivery='not_sent', updated_at=? "
                "WHERE id=? AND user=? AND status!='cancelled'",
                (scheduled_utc, now_iso(), rid, user),
            )
            self.db.commit()
            return cur.rowcount

    def due_reminders(self, now_utc: str, stale_before_utc: str | None = None) -> list[dict[str, Any]]:
        """Confirmed reminders that are due and not yet sent. Ones older than `stale_before_utc` (the agent was
        offline at the time) are marked 'expired' instead of being sent late."""
        with self._lock:
            if stale_before_utc:
                self.db.execute("UPDATE reminders SET delivery='expired', updated_at=? WHERE status='confirmed' "
                                "AND delivery='not_sent' AND scheduled_utc<?", (now_iso(), stale_before_utc))
                self.db.commit()
            rows = self.db.execute(
                "SELECT * FROM reminders WHERE status='confirmed' AND delivery='not_sent' AND scheduled_utc<=?",
                (now_utc,),
            ).fetchall()
        return [{**dict(r), "points": json.loads(r["points"])} for r in rows]

    def claim_reminder(self, rid: str) -> bool:
        """Atomically moves a reminder from not_sent to sending, so it can never be sent twice."""
        with self._lock:
            cur = self.db.execute("UPDATE reminders SET delivery='sending', updated_at=? WHERE id=? AND "
                                  "delivery='not_sent' AND status='confirmed'", (now_iso(), rid))
            self.db.commit()
            return cur.rowcount == 1

    def unseen_due(self, user: str, now_utc: str) -> list[dict[str, Any]]:
        """This user's confirmed reminders that are due but have no acknowledgement yet."""
        with self._lock:
            rows = self.db.execute(
                "SELECT * FROM reminders WHERE user=? AND status='confirmed' AND scheduled_utc<=? AND "
                "delivery IN ('not_sent','send_attempted','failed','expired') ORDER BY scheduled_utc", (user, now_utc),
            ).fetchall()
        return [{**dict(r), "points": json.loads(r["points"])} for r in rows]

    def mark_delivery(self, rid: str, delivery: str, msg_id: str | None = None) -> None:
        with self._lock:
            if msg_id:
                self.db.execute(
                    "UPDATE reminders SET delivery=?, sent_msg_id=?, updated_at=? WHERE id=?",
                    (delivery, msg_id, now_iso(), rid),
                )
            else:
                self.db.execute("UPDATE reminders SET delivery=?, updated_at=? WHERE id=?", (delivery, now_iso(), rid))
            self.db.commit()

    def acknowledge_by_msg(self, user: str, msg_id: str) -> bool:
        """A ChatAcknowledgement for a reminder message confirms it reached the user's agent."""
        with self._lock:
            cur = self.db.execute(
                "UPDATE reminders SET delivery='acknowledged', updated_at=? WHERE user=? AND sent_msg_id=?",
                (now_iso(), user, msg_id),
            )
            self.db.commit()
            return cur.rowcount > 0
