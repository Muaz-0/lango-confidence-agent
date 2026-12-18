# Architecture

```
ASI:One chat / Agentverse chat / any uAgent
        │  Agent Chat Protocol (ChatMessage ⇄ ChatAcknowledgement), via Agentverse mailbox
        ▼
agent.py ─ uAgent "lango-confidence-agent"
  • on ChatMessage: acknowledge first → parse (text, card response, JSON-text fallback, start/end session,
    attachments refused politely) → per-user lock → LangoService.handle → reply ChatMessage(Text + card)
  • on ChatAcknowledgement: marks a reminder "acknowledged" if it acknowledges a reminder message
  • every 60 s: sends confirmed, due reminders → "send_attempted"
        │
        ▼
lango_agent/service.py ─ LangoService (deterministic router + 11 core functions)
  ├─ store.py         SQLite: missions (JSON + status), users (active mission), reminders. Every query takes `user`.
  ├─ llm.py           ASI:One /chat/completions (the only model provider). Errors become readable messages.
  ├─ prompts.py       6 prompts: intake, persona, prep, roleplay, evaluate, compare-real
  ├─ metrics.py       rubric (10 criteria) + deterministic text measurements + attempt comparison
  ├─ schedule.py      deterministic practice schedule with time-zone handling
  ├─ context_bridge.py pasted text → context items; Connector interface for future integrations
  └─ cards.py         ASI:One card payloads (form / review), validated against the SDK schema in tests
```

## Mission state machine

`intake → ready → prepared → simulating → evaluated → (simulating again | prepared | intake)`

Any other transition raises `InvalidState`. While a mission is `simulating`, every message except `end` goes to the
simulated counterpart. Coaching cannot appear during practice: the router never calls the evaluator in that state, the
roleplay prompt forbids feedback, and `_in_character` removes any line that starts like feedback or a tip.

## The 11 required functions (all in `LangoService`)

| Function | Model call? | Notes |
|---|---|---|
| `create_mission` | 1 (intake) | creates `M-XXXXXXXX`, makes it active |
| `update_mission_context` | 1, or 0 for form fields | merges fields; facts tagged confirmed/inferred; conflicts surfaced |
| `build_communication_persona` | 1 only if evidence exists | without evidence: neutral profile, every trait "unknown", labelled |
| `generate_preparation_pack` | 1 | validated: all sections present, 3 talking points |
| `start_simulation` | 1 | attempt ≥2 gets a "use different questions" instruction listing earlier lines |
| `process_simulation_turn` | 1 | last 20 turns sent; input capped at 4000 characters; a failed call does not lose the turn order |
| `end_simulation` | 0 | an empty practice is cancelled, not evaluated |
| `evaluate_simulation` | 1 | rubric cleaned deterministically (unknown criteria, scores outside 1–5 dropped); ≥5 criteria required |
| `create_improvement_plan` | 0 | deterministic from the evaluation; before/after rows from `metrics.compare` |
| `generate_training_schedule` | 0 | 2 days / 1 day / 1 hour / 15 minutes before, sized to the time left; no night or past slots |
| `compare_real_transcript` | 1 | needs speaker labels; asks which speaker is the user; only the user's lines get measurements |

## Reminders: what "delivered" means

A reminder row stores the mission ID, reminder ID, UTC time, time zone, purpose, points, `status`
(proposed/confirmed/cancelled) and `delivery` (not_sent/send_attempted/acknowledged/failed).
- Only `confirmed` reminders are sent, and each is sent once.
- After `ctx.send` the delivery state is `send_attempted`. It is not called delivered.
- It becomes `acknowledged` only when the recipient's client sends a `ChatAcknowledgement` for that message ID, from
  the same user address.
- Reminders are sent only while the agent process is running.

## Context Bridge

`Connector` is a protocol with `load(payload) -> {source, kind, text, truncated}`. Only `PastedTextConnector` is
implemented. `PLANNED_CONNECTORS` lists integrations that do **not** exist (Gmail, Outlook, calendars, documents,
Slack, Teams). They would be implemented as new `Connector` classes with user-granted OAuth. None are claimed or
simulated.

## Security and privacy

- Secrets are read only from the environment (`.env`, which git ignores). `private_keys.json` and `*.db` are ignored
  too.
- Per-user isolation: every store method filters by the sender address. Tests check that one user cannot read, switch
  to, cancel or acknowledge another user's data.
- Logs hold no message content. Unexpected errors log a stack trace only, and the user gets a generic message.
- Input limits: 4,000 characters per practice turn, 12,000 per context item, 40,000 per mission (oldest trimmed first).
