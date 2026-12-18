"""Fetch.ai layer: Agent Chat Protocol parsing, acknowledgements, cards in replies, reminders (LOCAL, mocked context).
These do not contact Agentverse or ASI:One."""
import asyncio
import json
import os
import uuid

import pytest

from conftest import SCENARIO, Clock, FakeLLM


@pytest.fixture
def agent_mod(tmp_path, monkeypatch):
    os.environ["LANGO_DB_PATH"] = str(tmp_path / "agent.db")
    import agent as agent_mod
    from lango_agent.service import LangoService
    from lango_agent.store import Store
    monkeypatch.setattr(agent_mod, "service", LangoService(Store(str(tmp_path / "agent.db")), FakeLLM(), Clock()))
    return agent_mod


class FakeCtx:
    def __init__(self, status=None):
        self.sent, self.status = [], status
        self.session = uuid.uuid4()

        class L:
            def info(self, *a): pass
            def warning(self, *a): pass
            def exception(self, *a): pass
        self.logger = L()

        class A:
            identity = None
        self.agent = A()

    async def send(self, to, msg):
        self.sent.append((to, msg))
        return self.status


def run(coro):
    return asyncio.run(coro)


def test_protocol_is_the_official_chat_spec(agent_mod):
    from uagents_core.contrib.protocols.chat import chat_protocol_spec
    assert agent_mod.protocol.spec.name == chat_protocol_spec.name == "AgentChatProtocol"
    assert agent_mod.protocol.digest in agent_mod.agent.protocols
    assert agent_mod.agent.address.startswith("agent1")


def test_chat_message_is_acknowledged_first_then_answered(agent_mod):
    from uagents_core.contrib.protocols.chat import ChatAcknowledgement, ChatMessage, MetadataContent, TextContent
    ctx, msg = FakeCtx(), ChatMessage(content=[TextContent(text=SCENARIO)])
    run(agent_mod.on_chat(ctx, "agent1quser", msg))
    first, reply = ctx.sent[0][1], ctx.sent[1][1]
    assert isinstance(first, ChatAcknowledgement) and first.acknowledged_msg_id == msg.msg_id
    assert isinstance(reply, ChatMessage) and isinstance(reply.content[0], TextContent)
    assert isinstance(reply.content[1], MetadataContent)  # card, with the text above as fallback
    assert "M-" in reply.content[0].text


def test_card_response_and_json_text_fallback(agent_mod):
    from uagents_core.contrib.protocols.chat import ChatMessage, MetadataContent, TextContent
    from uagents_core.contrib.protocols.chat.cards import extract_card_response
    meta = {"card_protocol_version": "1", "card_id": str(uuid.uuid4()),
            "selection": json.dumps({"action": "schedule", "date": "2026-12-21", "time": "10:00"})}
    m1 = ChatMessage(content=[MetadataContent(metadata=meta)])
    assert extract_card_response(m1.content[0]) is not None
    assert agent_mod.parse_inbound(m1) == ("", {"action": "schedule", "date": "2026-12-21", "time": "10:00"}, None)
    cancelled = ChatMessage(content=[MetadataContent(metadata={**meta, "cancelled": "true"})])
    assert agent_mod.parse_inbound(cancelled)[2] == "cancelled"
    m2 = ChatMessage(content=[TextContent(text='{"action": "end"}')])
    assert agent_mod.parse_inbound(m2) == ("", {"action": "end"}, None)


def test_start_session_greets(agent_mod):
    from uagents_core.contrib.protocols.chat import ChatMessage, StartSessionContent
    replies = run(agent_mod.respond("u", *agent_mod.parse_inbound(ChatMessage(content=[StartSessionContent()]))))
    assert "Lango Confidence Agent" in replies[0]["text"]


def test_reminder_send_marks_attempt_and_ack_confirms(agent_mod):
    svc = agent_mod.service
    svc.handle("agent1quser", SCENARIO)
    svc.handle("agent1quser", "schedule 2026-12-21 10:00 Europe/London")
    ctx = FakeCtx()
    run(agent_mod.send_due_reminders(ctx))
    assert ctx.sent == []  # proposed reminders are never sent
    svc.handle("agent1quser", "confirm reminders")
    from datetime import datetime, timedelta, timezone
    due = (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat(timespec="minutes")
    svc.store.db.execute("UPDATE reminders SET scheduled_utc=?", (due,))
    run(agent_mod.send_due_reminders(ctx))
    assert len(ctx.sent) == 4 and "practice reminder" in ctx.sent[0][1].content[0].text
    rems = svc.store.reminders("agent1quser")
    assert {r["delivery"] for r in rems} == {"send_attempted"}
    run(agent_mod.send_due_reminders(ctx))
    assert len(ctx.sent) == 4  # never sent twice

    from uagents_core.contrib.protocols.chat import ChatAcknowledgement
    run(agent_mod.on_ack(ctx, "agent1quser", ChatAcknowledgement(acknowledged_msg_id=ctx.sent[0][1].msg_id)))
    run(agent_mod.on_ack(ctx, "agent1qother", ChatAcknowledgement(acknowledged_msg_id=ctx.sent[1][1].msg_id)))
    deliveries = sorted(r["delivery"] for r in svc.store.reminders("agent1quser"))
    assert deliveries == ["acknowledged", "send_attempted", "send_attempted", "send_attempted"]


def test_unexpected_error_still_answers(agent_mod, monkeypatch):
    from uagents_core.contrib.protocols.chat import ChatMessage, TextContent

    def boom(*a, **k):
        raise RuntimeError("private details")
    monkeypatch.setattr(agent_mod.service, "handle", boom)
    ctx = FakeCtx()
    run(agent_mod.on_chat(ctx, "u", ChatMessage(content=[TextContent(text=SCENARIO)])))
    assert "something went wrong" in ctx.sent[1][1].content[0].text
