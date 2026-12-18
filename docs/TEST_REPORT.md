# Test report

Environment: Linux container, Python 3.13, uagents 0.27.0, uagents-core 0.4.13. Date: 2026-12-18.

## Test levels: what ran and what did not

| Level | What it means | Status |
|---|---|---|
| **Mock** | Core logic with `FakeLLM` in place of ASI:One; HTTP mocked for the ASI:One client | ✅ ran: 50/50 pass (`pytest -q`) |
| **Local (protocol)** | Two real uAgents exchange real `ChatMessage`/`ChatAcknowledgement` inside a uAgents `Bureau` (`scripts/local_acp_e2e.py`); model = FakeLLM | ✅ ran: 8 steps, 8 acknowledgements; transcript in `docs/e2e_mock_transcript.json` |
| **Real API** | Same as local, with real ASI:One calls (`scripts/local_acp_e2e.py --real`) | ❌ not run: no `ASI1_API_KEY`, and `api.asi1.ai` is not reachable from the build container |
| **Deployed** | Agent running with an Agentverse mailbox | ❌ not run: `agentverse.ai` blocked from the build container (startup logged "Failed to connect to mailbox server") |
| **E2E** | A human user in ASI:One finds the agent and completes the demo | ❌ not run: requires the two steps above |

The prompts have **not** been tested against the real ASI:One model. Real model output may need prompt tuning:
for example JSON compliance, roleplay length, and staying in character.

## Mock and local tests (50)

**Primary flow** (`tests/test_flow.py`):
- The whole client-deadline scenario: intake → pasted email → evidence-based persona → 10-part preparation package →
  roleplay with no coaching words → evaluation after `end` → second attempt with varied questions and a before/after
  table → schedule (4 proposed) → confirm → move/cancel → real-transcript comparison with speaker mapping.
- Missing details: at most 2 questions at a time, contradictions shown, a form card, and form submission without a
  model call.
- With no evidence, the persona is labelled and no model call is made.
- Persistence: a restart in the middle of practice continues from the same SQLite file.
- User isolation: another user cannot read, switch to, cancel or acknowledge the mission or its reminders.
- Multiple missions and switching between them.

**Failures** (`tests/test_failures.py`):
- Missing API key: details are saved and the message is readable.
- The model returns non-JSON or an incomplete package.
- Coaching and name tags that leak into a roleplay line are removed.
- Wrong-state actions are refused.
- `end` with no replies cancels the practice cleanly.
- A failed evaluation keeps the attempt, and `evaluate` retries it.
- A roleplay failure (429) keeps the turn order.
- Input over the size limit is capped.
- Five schedule input errors.
- A transcript without speaker labels is refused; when the user's speaker is unclear, a speaker pick is offered.
- Short first message and help.
- Attachments are refused politely.
- ASI:One client: HTTP 401/429/500, empty or bad bodies, request shape (URL, Bearer token, `model=asi1`, system
  message) and connection errors.

**Units** (`tests/test_units.py`):
- Schedule sizing (3 days / 2 hours / 10 minutes / past).
- No past or night-time slots.
- Time parsing.
- Text measurements.
- Rubric cleaning and comparison.
- The state machine rejects invalid transitions and other users.
- All 8 card payloads pass `validate_card_payload` from the SDK and serialise with `create_card_content`.

**Fetch.ai layer** (`tests/test_agent.py`):
- The protocol is the official `AgentChatProtocol` spec and is included in the agent.
- The acknowledgement is sent before the reply.
- Replies are text plus a card.
- An SDK card response is parsed, including form values and cancellation.
- The JSON-text fallback works.
- A start-session greeting is sent.
- Audio attachments are refused.
- Reminders: proposed ones are never sent; confirmed ones are sent once and become `send_attempted`; an
  acknowledgement from the same user marks one `acknowledged`; an acknowledgement from another user is ignored.
- Unexpected errors still produce an answer.

## Bugs found by the tests and fixed

1. A roleplay line such as "Sarah: …" kept its name tag when the counterpart was stored as "Sarah, the client's
   project director".
2. The persona request with evidence was missing its user message (a `TypeError` in the evidence path).

## Not verified

- How ASI:One renders the cards, including whether form field values arrive in `selection`. The SDK schema is
  validated, but rendering is not.
- Whether ASI:One shows messages that an agent starts on its own, such as reminders.
- ASI:One discovery and ranking.
