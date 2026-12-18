"""LOCAL end-to-end check over the real Agent Chat Protocol: a client uAgent talks to Lango inside a uAgents Bureau
(in-process message routing, no Agentverse, no internet). The model is FakeLLM unless --real is given
(then ASI1_API_KEY from .env is used and real ASI:One calls are made).

    python scripts/local_acp_e2e.py          # mock model
    python scripts/local_acp_e2e.py --real   # real ASI:One model (needs ASI1_API_KEY)
"""
import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
REAL = "--real" in sys.argv
os.environ["LANGO_DB_PATH"] = str(Path(tempfile.mkdtemp()) / "e2e.db")
os.environ.setdefault("AGENT_SEED_PHRASE", "local e2e seed phrase for lango confidence agent")

from uagents import Agent, Bureau, Context  # noqa: E402
from uagents_core.contrib.protocols.chat import (  # noqa: E402
    ChatAcknowledgement, ChatMessage, MetadataContent, TextContent)
from uagents_core.contrib.protocols.chat.cards import extract_card_response  # noqa: E402,F401

import agent as lango  # noqa: E402

if not REAL:
    from conftest import FakeLLM
    lango.service.llm = FakeLLM()

STEPS = [
    "I have a client call on Monday with Sarah, our client's project director. Our project is three weeks late "
    "because their API access came late, and I need to negotiate a new deadline of 15 January without losing their trust.",
    {"action": "prepare"},
    {"action": "practice"},
    "Hi Sarah, thanks for making time. I want to be upfront: the integration will be three weeks late.",
    "Your API access reached us on 2 December instead of 10 November. We can deliver on 15 January with weekly calls.",
    {"action": "end"},
    "schedule 2026-12-21 10:00 Europe/London",
    {"action": "confirm_reminders"},
]
client = Agent(name="e2e-client", seed="e2e client seed phrase for lango local test")
state = {"step": 0, "acks": 0, "log": [], "waiting": 0}


async def send_step(ctx: Context):
    if state["step"] >= len(STEPS):
        out = ROOT / "docs" / ("e2e_real_transcript.json" if REAL else "e2e_mock_transcript.json")
        out.write_text(json.dumps(state["log"], indent=1, ensure_ascii=False))
        print(f"E2E DONE: {len(STEPS)} steps, {state['acks']} acknowledgements -> {out.name}", flush=True)
        os._exit(0)
    s = STEPS[state["step"]]
    state["step"] += 1
    if isinstance(s, dict):  # a card button press, sent as a JSON text fallback
        content = [TextContent(text=json.dumps(s))]
    else:
        content = [TextContent(text=s)]
    state["log"].append({"from": "user", "text": s})
    await ctx.send(lango.agent.address, ChatMessage(content=content))


@client.on_event("startup")
async def start(ctx: Context):
    await send_step(ctx)


@client.on_message(ChatAcknowledgement)
async def acked(ctx: Context, sender: str, msg: ChatAcknowledgement):
    state["acks"] += 1


@client.on_message(ChatMessage)
async def got(ctx: Context, sender: str, msg: ChatMessage):
    await ctx.send(sender, ChatAcknowledgement(acknowledged_msg_id=msg.msg_id))
    text = "\n".join(c.text for c in msg.content if isinstance(c, TextContent))
    has_card = any(isinstance(c, MetadataContent) for c in msg.content)
    state["log"].append({"from": "lango", "text": text, "card": has_card})
    # Practice start sends two messages (intro + first line); wait for the in-character line.
    if text.startswith("*Practice") and "No feedback" in text:
        return
    await send_step(ctx)


if __name__ == "__main__":
    bureau = Bureau()
    bureau.add(lango.agent)
    bureau.add(client)
    bureau.run()
