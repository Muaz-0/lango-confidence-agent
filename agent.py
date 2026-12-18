"""Lango Confidence Agent: a Fetch.ai uAgent speaking the Agent Chat Protocol, discoverable through ASI:One.

Run:  python agent.py          (reads settings from .env; see START_HERE.md)
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from dotenv import load_dotenv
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

from lango_agent.context_bridge import ContextError, check_attachment
from lango_agent.llm import ASI1Client
from lango_agent.service import HELP, LangoService
from lango_agent.store import Store

load_dotenv()
ROOT = Path(__file__).parent
log = logging.getLogger("lango")

AGENT_NAME = os.getenv("AGENT_NAME", "lango-confidence-agent")
SEED = os.getenv("AGENT_SEED_PHRASE", "")
PORT = int(os.getenv("AGENT_PORT", "8001"))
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
    """Returns (text, card selection, special) from a ChatMessage. special: 'start' | 'end' | 'cancelled' | notice."""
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
        elif isinstance(item, ResourceContent):
            try:
                res = item.resource[0] if isinstance(item.resource, list) else item.resource
                check_attachment((res.metadata or {}).get("mime_type", ""))
            except ContextError as e:
                special = str(e)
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
    if special and special not in ("start", "end"):
        return [{"text": special, "card": None}]
    if not text and not selection:
        return []
    lock = _user_locks.setdefault(user, asyncio.Lock())
    async with lock:
        return await asyncio.to_thread(service.handle, user, text, selection)


@protocol.on_message(ChatMessage)
async def on_chat(ctx: Context, sender: str, msg: ChatMessage):
    await ctx.send(sender, ChatAcknowledgement(timestamp=datetime.now(timezone.utc), acknowledged_msg_id=msg.msg_id))
    text, selection, special = parse_inbound(msg)
    try:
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
    """Sends confirmed reminders that are due. Marks them 'send_attempted'; only an acknowledgement marks them
    'acknowledged'. Whether ASI:One shows agent-initiated messages to the user has not been verified."""
    now = datetime.now(timezone.utc).isoformat(timespec="minutes")
    for r in service.store.due_reminders(now):
        msg_id = uuid4()
        try:
            await ctx.send(r["user"], ChatMessage(content=[TextContent(text=reminder_text(r))], msg_id=msg_id))
            service.store.mark_delivery(r["id"], "send_attempted", str(msg_id))
        except Exception:
            ctx.logger.exception("Reminder send failed")
            service.store.mark_delivery(r["id"], "failed")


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
