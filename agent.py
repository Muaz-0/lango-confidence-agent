"""Lango Confidence Agent: a Fetch.ai uAgent speaking the Agent Chat Protocol, discoverable through ASI:One.

Run:  python agent.py          (reads settings from .env; see START_HERE.md)
"""
from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import logging
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

from dotenv import load_dotenv

load_dotenv()  # before project imports, so every module sees .env values
from uagents import Agent, Context, Protocol
from uagents_core.contrib.protocols.chat import (
    ChatAcknowledgement,
    ChatMessage,
    EndSessionContent,
    MetadataContent,
    ResourceContent,
    StartSessionContent,
    TextContent,
    chat_protocol_spec,
)
from uagents_core.contrib.protocols.chat.cards import create_card_content, extract_card_response
from uagents_core.storage import ExternalStorage
from uagents_core.types import DeliveryStatus

from lango_agent.context_bridge import MAX_ITEM_CHARS, TEXT_MIME, ContextError
from lango_agent.llm import ASI1Client
from lango_agent.service import HELP, LangoService
from lango_agent.store import Store

ROOT = Path(__file__).parent
log = logging.getLogger("lango")

AGENT_NAME = os.getenv("AGENT_NAME", "lango-confidence-agent")
SEED = os.getenv("AGENT_SEED_PHRASE", "")
PORT = int(os.getenv("AGENT_PORT", "8001"))
REMINDER_STALE_AFTER = timedelta(hours=2)  # reminders missed while the agent was offline are not sent late
MAX_ATTACHMENT_BYTES = 200_000
DESCRIPTION = ("Prepare for an important conversation: Lango builds a preparation package from your context, lets "
               "you rehearse with a realistic AI simulation of the other person, coaches you afterwards with a "
               "transparent rubric, compares attempts and plans your practice reminders.")

service = LangoService(Store(os.getenv("LANGO_DB_PATH", str(ROOT / "lango.db"))), ASI1Client())

agent = Agent(
    name=AGENT_NAME,
    seed=SEED or None,
    port=PORT,
    mailbox=True,
    handle_messages_concurrently=True,
    readme_path=str(ROOT / "README.md"),
    description=DESCRIPTION,
    publish_agent_details=True,
)
protocol = Protocol(spec=chat_protocol_spec)

# One message per user at a time: concurrent messages from the same user are processed in order.
_user_locks: dict[str, asyncio.Lock] = {}


def parse_inbound(msg: ChatMessage) -> tuple[str, dict | None, str | None]:
    """Returns (text, card selection, special) from a ChatMessage. special: 'start' | 'end' | 'cancelled'."""
    texts, selection, special = [], None, None
    for item in msg.content:
        if isinstance(item, TextContent):
            texts.append(item.text)
        elif isinstance(item, MetadataContent):
            resp = extract_card_response(item)
            if resp is not None:
                if resp.cancelled:
                    special = "cancelled"
                selection = dict(resp.selection or {})
                if resp.text:
                    texts.append(resp.text)
        elif isinstance(item, StartSessionContent):
            special = special or "start"
        elif isinstance(item, EndSessionContent):
            special = special or "end"
    text = "\n".join(t for t in texts if t).strip()
    # Fallback: some clients send the card selection as JSON text.
    if selection is None and text.startswith("{") and text.endswith("}"):
        try:
            data = json.loads(text)
            if isinstance(data, dict) and "action" in data:
                selection, text = data, ""
        except ValueError:
            pass
    return text, selection, special


def resources(msg: ChatMessage) -> list[tuple[str, str]]:
    """(resource_id, mime_type) for each attachment in the message."""
    out = []
    for item in msg.content:
        if isinstance(item, ResourceContent):
            res = item.resource[0] if isinstance(item.resource, list) else item.resource
            out.append((str(item.resource_id), (res.metadata or {}).get("mime_type", "")))
    return out


def fetch_attachment_text(identity, resource_id: str, mime: str) -> str:
    """Downloads an attachment from Agentverse storage with the agent's own identity (the pattern used by
    Fetch.ai's attachment examples) and returns its text. Only text formats are accepted."""
    if mime.split(";")[0].strip() not in TEXT_MIME | {"text/csv"}:
        raise ContextError(f"I can read text files (.txt, .md, .eml, .csv), not '{mime or 'unknown'}'. "
                           "For a PDF or Word file, paste the relevant text into the chat.")
    try:
        data = ExternalStorage(identity=identity).download(resource_id)
    except Exception as e:  # network, permission or format problems: never crash the handler
        raise ContextError("I couldn't open that file. Please paste its text into the chat instead.") from e
    raw = data.get("contents", "") if isinstance(data, dict) else ""
    try:
        blob = base64.b64decode(raw, validate=True) if isinstance(raw, str) else bytes(raw)
    except (ValueError, TypeError):
        blob = raw.encode() if isinstance(raw, str) else b""
    if len(blob) > MAX_ATTACHMENT_BYTES:
        blob = blob[:MAX_ATTACHMENT_BYTES]
    text = blob.decode("utf-8", errors="replace").strip()
    if len(text) < 20:
        raise ContextError("That file looks empty. Please paste its text into the chat instead.")
    return text[: MAX_ITEM_CHARS * 2]


def user_tag(sender: str, session) -> str:
    """Short, non-reversible tag for logs, to check per-user separation without logging addresses or content."""
    return hashlib.sha256(sender.encode()).hexdigest()[:8] + f"/{str(session)[:8]}"


def to_message(r: dict) -> ChatMessage:
    content: list = [TextContent(text=r["text"])]
    if r.get("card") is not None:
        content.append(create_card_content(r["card"]))
    return ChatMessage(content=content)


async def respond(user: str, text: str, selection: dict | None, special: str | None) -> list[dict]:
    if special == "start" and not text and not selection:
        m = service.store.active_mission(user)
        return [{"text": HELP if not m else f"Welcome back. {service.status_text(user, m)}", "card": None}]
    if special == "cancelled":
        return [{"text": "No problem. Type your answer instead, or say **help**.", "card": None}]
    if not text and not selection:
        return []
    lock = _user_locks.setdefault(user, asyncio.Lock())
    async with lock:
        return await asyncio.to_thread(service.handle, user, text, selection)


@protocol.on_message(ChatMessage)
async def on_chat(ctx: Context, sender: str, msg: ChatMessage):
    await ctx.send(sender, ChatAcknowledgement(timestamp=datetime.now(timezone.utc), acknowledged_msg_id=msg.msg_id))
    ctx.logger.info(f"chat message from {user_tag(sender, ctx.session)}")
    text, selection, special = parse_inbound(msg)
    try:
        files = resources(msg)
        if files:
            replies = []
            lock = _user_locks.setdefault(sender, asyncio.Lock())
            for rid, mime in files[:3]:
                try:
                    identity = getattr(ctx.agent, "identity", None) or agent._identity
                    body = await asyncio.to_thread(fetch_attachment_text, identity, rid, mime)
                    async with lock:
                        replies += await asyncio.to_thread(service.import_attachment, sender, body)
                except ContextError as e:
                    replies.append({"text": str(e), "card": None})
            if text or selection:
                replies += await respond(sender, text, selection, special)
        else:
            if service.is_slow(sender, text, selection):
                await ctx.send(sender, ChatMessage(content=[TextContent(text="Working on it… this can take up to a minute.")]))
            replies = await respond(sender, text, selection, special)
    except Exception:  # never leave the user without an answer; never log their content
        ctx.logger.exception("Unhandled error while processing a message")
        replies = [{"text": "Sorry, something went wrong on my side. Please try again.", "card": None}]
    for r in replies:
        await ctx.send(sender, to_message(r))


@protocol.on_message(ChatAcknowledgement)
async def on_ack(ctx: Context, sender: str, msg: ChatAcknowledgement):
    if service.store.acknowledge_by_msg(sender, str(msg.acknowledged_msg_id)):
        ctx.logger.info("Reminder acknowledged by the user's client")


def reminder_text(r: dict) -> str:
    points = "\n".join(f"- {p}" for p in r["points"][:4])
    return f"⏰ **Lango practice reminder** ({r['id']}, mission {r['mission_id']})\n{r['purpose']}\n{points}"


@agent.on_interval(period=60.0)
async def send_due_reminders(ctx: Context):
    """Sends confirmed reminders that are due. A reminder is claimed atomically first, so it is never sent twice.
    The transport result decides 'send_attempted' or 'failed'; only a ChatAcknowledgement from the user's client
    marks it 'acknowledged'. Whether ASI:One shows agent-initiated messages to its users is not verified."""
    now = datetime.now(timezone.utc)
    stale = (now - REMINDER_STALE_AFTER).isoformat(timespec="minutes")
    for r in service.store.due_reminders(now.isoformat(timespec="minutes"), stale_before_utc=stale):
        if not service.store.claim_reminder(r["id"]):
            continue
        msg_id = uuid4()
        try:
            status = await ctx.send(r["user"], ChatMessage(content=[TextContent(text=reminder_text(r))], msg_id=msg_id))
            ok = getattr(status, "status", None) != DeliveryStatus.FAILED
        except Exception:
            ctx.logger.exception("Reminder send failed")
            ok = False
        service.store.mark_delivery(r["id"], "send_attempted" if ok else "failed", str(msg_id))


@agent.on_event("startup")
async def startup(ctx: Context):
    ctx.logger.info(f"Lango Confidence Agent address: {agent.address}")
    if not service.llm.configured:
        ctx.logger.warning("ASI1_API_KEY is not set: the agent will answer but cannot coach. See START_HERE.md.")
    if not SEED:
        ctx.logger.warning("AGENT_SEED_PHRASE is not set: the address changes every run. See START_HERE.md.")


agent.include(protocol, publish_manifest=True)

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    agent.run()
