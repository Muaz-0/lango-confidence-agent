# Test report

Last run: 2026-12-18, branch `fix/agent-validation`. Linux container, Python 3.13, uagents 0.27.0,
uagents-core 0.4.13.

## Summary: what is verified and what is not

| Level | Status | How |
|---|---|---|
| Mock tests (unit + mock integration) | ✅ **75/75 pass** | `pytest -q`. The model is replaced by `FakeLLM`, and HTTP is mocked for the ASI:One client. |
| Local integration (Chat Protocol) | ✅ **9/9 checks pass** | `python scripts/local_acp_e2e.py`. Two real uAgents exchange real `ChatMessage`/`ChatAcknowledgement` in a uAgents `Bureau`. The model is a mock. |
| Agent startup | ✅ starts | `python agent.py` prints the address and inspector link, and starts the server and the mailbox client. |
| Readiness check | ✅ runs, reports NOT READY here | `python scripts/preflight.py`. No key, no seed, and no network to Agentverse in the build container. |
| Real ASI:One API | ❌ **not run** | No `ASI1_API_KEY` was provided, and `api.asi1.ai` is blocked from the build container. |
| Agentverse deployment | ❌ **not verified** | The mailbox connection fails because `agentverse.ai` is blocked from the build container. |
| ASI:One discovery | ❌ **not verified** | Needs the deployment above. |
| Full user workflow in ASI:One | ❌ **not verified** | Needs the deployment above. |
| Card rendering in ASI:One | ❌ **not verified** | Payloads pass the SDK schema check, but that is not the same as rendering correctly. |

**No real AI output has been tested.** Every coaching text seen in tests comes from fixed mock answers. Prompt
quality must be judged with `python scripts/local_acp_e2e.py --real` once a key is available.

## Repair phase: problems found and fixed (each has a test)

**Configuration**
1. `ASI1_MODEL` and `ASI1_BASE_URL` from `.env` were ignored. They were read when the module was imported, which
   happened before `.env` was loaded. They are now read when the client is created, and `.env` loads first.

**Reminders**
2. Rescheduling left the old confirmed reminders active, so two sets fired. Confirming a new schedule now cancels
   the old unsent set. Until then, the old set stays active.
3. Reminders that came due while the agent was offline were all sent late, possibly after the meeting. They now
   expire after 2 hours (`delivery = expired`).
4. Reminders were not claimed before sending, so a slow send could repeat one. They are now claimed atomically
   (`not_sent → sending`) and can never be sent twice.
5. The transport result of `ctx.send` was ignored. A `FAILED` status now records `delivery = failed`.
6. Reminders only reached the user if the agent sends messages on its own, which is unverified in ASI:One. Two
   supported paths were added:
   - (a) due reminders appear at the top of the next reply when the user writes (`shown_in_reply`);
   - (b) on confirmation, each reminder gets a pre-filled **Google Calendar** and **Outlook** "add event" link. No
     account access is needed, and nothing is created until the user saves the event.
7. `reminders` showed raw UTC timestamps. It now shows local time in the user's time zone.

**Trust and accuracy**
8. Persona "evidence" quotes were accepted even when invented. A quote is kept only if it appears word for word in
   the evidence.
9. Evaluation quotes were never checked. Rubric quotes that are not in the user's lines show as
   "(no exact quote)", and "You said → Better" examples with invented quotes are dropped.
10. Preparation silently left out inferred facts. They are now passed to the model labelled as inferred, and the
    model is told to treat them as "if" or as questions.
11. Reasoning models can put `<think>…</think>` in their output. It is now removed before parsing or display.
12. A reply cut off at the token limit gave a confusing JSON error. It now gives a clear "cut off" message.
13. Invalid JSON failed the step at once. There is now exactly one repair request, sent only when needed.
14. A package with fewer than three talking points was accepted. It is now rejected.

**Conversation quality**
15. Follow-up questions were fixed generic sentences. The intake call (the same single call as before) now also
    returns up to 2 questions specific to the situation, such as "What is the earliest date you can firmly commit
    to?".
16. The roleplay had no fixed character per attempt. Each attempt now has:
    - a fixed speaking style taken from the profile (length, formality, directness);
    - a mindset (attempt 1 skeptical, attempt 2 short on time, attempt 3 under pressure);
    - a fixed set of focus points that rotates between attempts.

    The prompt now also tells the counterpart to press when an answer is vague, re-ask a dodged question in new
    words, and answer the user's questions in character without inventing facts.

**Routing and efficiency**
17. Plain `revise` was not recognised. It was treated as mission information and cost a model call.
18. Short replies such as "ok thanks", or `end` outside practice, cost a model call. They are now answered
    without one.

**Reliability**
19. Storage writes checked state outside the lock, and reads used no lock. All database access is now serialised.
20. Steps that take a long time gave no feedback. The agent now sends "Working on it…" before them.

**Attachments**
21. Every attachment was refused. Text files (`.txt`, `.md`, `.eml`, `.csv`) are now downloaded from Agentverse
    storage with the agent's own identity, using the SDK's `ExternalStorage`, and added as context. Other formats get
    a clear "paste the text" message. Download in ASI:One is **not verified**.

**Test tooling**
22. The local protocol test advanced on the "Working on it…" message. It now waits for the real answer and checks
    9 conditions itself.

## Test inventory (75)

- `test_flow.py`:
  - the primary scenario end to end, including calendar links and local-time display;
  - missing details;
  - no-evidence persona;
  - restart persistence;
  - user isolation;
  - multiple missions.
- `test_failures.py`:
  - missing key;
  - invalid or incomplete model output;
  - leaks of coaching or name tags;
  - wrong-state actions;
  - empty practice;
  - evaluation retry;
  - roleplay failure;
  - input limits;
  - schedule input errors;
  - speaker labels;
  - attachments;
  - ASI:One HTTP errors and request shape.
- `test_units.py`:
  - schedule sizing and night/past rules;
  - time parsing;
  - metrics;
  - rubric;
  - state machine;
  - all 8 cards against the SDK schema.
- `test_agent.py`:
  - official protocol spec;
  - acknowledgement first;
  - text + card replies;
  - card responses (selection, form values, cancel);
  - JSON-text fallback;
  - session start;
  - reminder send once / acknowledge / ignore other users' acknowledgements;
  - error fallback.
- `test_repairs.py`: one or more tests for each repair above.

## What only real services can confirm (manual steps in MANUAL_STEPS.md)

- Real ASI:One output quality: JSON compliance, roleplay realism, and coaching usefulness.
- The Agentverse mailbox connection, and the manifest published.
- The agent is found in ASI:One search, and a chat works.
- Cards render in ASI:One, and form field values arrive in `selection`.
- Agent-initiated reminder messages appear in ASI:One.
- Different ASI:One users arrive with different sender addresses. The agent logs a short hashed user tag
  (`chat message from 1a2b3c4d/…`) so you can check this without logging addresses or content.
- Text attachments sent in ASI:One can be downloaded.
