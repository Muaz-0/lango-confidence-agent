"""Lango Context Bridge: brings user-provided material into a mission.

MVP connectors only read text the user chose to paste or send. Nothing scans accounts.
Future connectors (Gmail, Outlook, calendars, Slack, Teams) must implement `Connector`, use explicit
OAuth consent with narrow scopes, and only import items the user selects. None are implemented yet."""
from __future__ import annotations

import re
from typing import Protocol

MAX_ITEM_CHARS = 12000
MAX_TOTAL_CHARS = 40000
TEXT_MIME = {"text/plain", "text/markdown", "message/rfc822"}


class ContextError(ValueError):
    pass


class Connector(Protocol):
    name: str

    def load(self, payload: str) -> dict: ...


def classify(text: str) -> str:
    t = text.strip()
    if re.search(r"^(from|subject|to|sent):", t, re.I | re.M) or re.match(r"^(hi|hello|dear)\b", t, re.I):
        return "email"
    labelled = re.findall(r"^\s*([A-Z][\w .'-]{0,30}):\s+\S", t, re.M)
    if len(labelled) >= 3 and len(set(labelled)) >= 2:
        return "transcript"
    return "notes"


class PastedTextConnector:
    """Text the user pasted into the chat: emails, message excerpts, notes, transcripts, document text."""
    name = "pasted_text"

    def load(self, payload: str) -> dict:
        text = (payload or "").strip()
        if len(text) < 20:
            raise ContextError("That is too short to use as context. Paste the full email, notes or excerpt.")
        truncated = len(text) > MAX_ITEM_CHARS
        return {"source": self.name, "kind": classify(text), "text": text[:MAX_ITEM_CHARS], "truncated": truncated}


def check_attachment(mime_type: str) -> None:
    """Attachments are not fetched in the MVP; tell the user what works instead."""
    if mime_type not in TEXT_MIME:
        raise ContextError(f"Attachments of type '{mime_type or 'unknown'}' are not supported yet. "
                           "Please paste the text into the chat instead.")
    raise ContextError("Reading attached files is not available yet. Please paste the text into the chat.")


def add_context(mission: dict, item: dict) -> dict:
    """Appends an item, keeping the mission's total context within limits (oldest trimmed first)."""
    items = mission.setdefault("context", [])
    items.append(item)
    while sum(len(i["text"]) for i in items) > MAX_TOTAL_CHARS and len(items) > 1:
        items.pop(0)
    return item


PLANNED_CONNECTORS = ["gmail", "outlook", "google_calendar", "microsoft_calendar", "documents", "slack", "teams"]
