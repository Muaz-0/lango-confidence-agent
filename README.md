# Lango Confidence Agent

![tag:innovationlab](https://img.shields.io/badge/innovationlab-3D8BD3)
![tag:asi1-llm-agent](https://img.shields.io/badge/asi1-3D8BD3)

**Prepare for an important conversation, rehearse it with a realistic AI simulation of the other person, and get
honest coaching afterwards.** Lango Confidence Agent is a Fetch.ai uAgent. It speaks the Agent Chat Protocol and
uses ASI:One as its only language model.

> Example: *"I have a client call tomorrow. Our project is three weeks late and I need to negotiate a new deadline
> without losing their trust."*

## What it does

1. **Understands the situation.** It extracts topic, counterpart, relationship, goal and situation. It asks at most two
   questions at a time, keeps confirmed and inferred facts apart, and points out contradictions.
2. **Uses your context.** Paste emails, message excerpts, notes or transcripts, or attach a text file (.txt, .md,
   .eml, .csv). Lango only knows what you share.
3. **Builds a communication profile** of the other person from that evidence, quoting it. Without evidence the profile
   is labelled *"AI-generated simulation profile"* and every trait is marked unknown.
4. **Writes a preparation package:** objective, summary, opening line, three talking points, questions to ask,
   questions they may ask, likely objections with answers, useful expressions, and a closing.
5. **Runs a realistic practice conversation.** Lango plays the other person, pushes back and asks follow-up questions.
   **There is no feedback, correction or score during practice.**
6. **Coach Mode starts after you say `end`.** You get strengths, weak moments, three top improvements and better
   versions of your own sentences. Every score comes from a 10-criterion rubric, and each score quotes your words as
   evidence. Text measurements are shown openly as numbers: hedging, filler words, concrete details, questions asked
   and similar.
7. **Second attempt.** The scenario stays the same but the questions are new. The same rubric and measurements are
   used, and a before/after table is shown.
8. **Practice schedule.** Reminders are fitted to the time left before your conversation. They are only *proposed*
   until you confirm them, and you can move or cancel each one. Confirmed reminders come with one-click Google
   Calendar and Outlook links. Lango also shows due reminders when you next write, and tries to message you while it
   is running.
9. **Real conversation review.** Paste a transcript with speaker labels and Lango compares it with your practice. Only
   your own lines are assessed.

Lango does **not** measure psychological confidence, does not analyse voice (there is no audio), does not record
anything, and has no access to your email, calendar or chat apps.

## Talk to it

| Say | What happens |
|---|---|
| a description of your conversation | starts a mission |
| an email, notes or transcript | added as context |
| `prepare`, `revise <note>` | builds or rewrites your preparation package |
| `practice` … `end` | runs a practice conversation, then gives coaching |
| `schedule 2026-12-21 10:00 Europe/London` | proposes practice reminders |
| `confirm reminders`, `reminders`, `move reminder R-… 2026-12-20 09:00`, `cancel reminder R-…` | manages reminders |
| `compare` + transcript (`Me: …` / `Client: …`) | compares a real conversation with your practice |
| `status`, `missions`, `switch M-…`, `new mission`, `help` | mission management |

In ASI:One, most steps also appear as **interactive cards** (forms and approve/reject buttons). Every card also comes
with the full text, so the agent works in any chat client.

## Run it

Non-programmers: follow **[START_HERE.md](START_HERE.md)**. Developers:

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env    # then add ASI1_API_KEY and AGENT_SEED_PHRASE
python agent.py         # prints the agent address and an Agentverse inspector link
python scripts/preflight.py        # readiness check (2 tiny real ASI:One calls if a key is set)
pytest -q               # 75 tests, no network or keys needed
python scripts/local_acp_e2e.py   # two agents talk over the Chat Protocol locally (mock model)
python scripts/local_acp_e2e.py --real   # the same with real ASI:One (needs ASI1_API_KEY)
```

## Project layout

- `agent.py`: the uAgent with the Chat Protocol handlers, cards, acknowledgements and reminder sending.
- `lango_agent/service.py`: the mission flow and the 11 core functions.
- `lango_agent/store.py`: SQLite storage with per-user isolation and a mission state machine.
- `lango_agent/llm.py`: the ASI:One client (`https://api.asi1.ai/v1`).
- `lango_agent/metrics.py`: the rubric and the deterministic text measurements.
- `lango_agent/schedule.py`: the practice schedule.
- `lango_agent/context_bridge.py`: pasted-text context and the connector interface.
- `lango_agent/cards.py`: the ASI:One cards.
- `lango_agent/prompts.py`: the model prompts.
- `docs/`: [architecture](docs/ARCHITECTURE.md), [tests](docs/TEST_REPORT.md), [demo](docs/DEMO.md),
  [submission](docs/SUBMISSION.md), [manual steps](docs/MANUAL_STEPS.md) and [research notes](docs/RESEARCH.md).

## Privacy

Data is stored in a local SQLite file, separated by each sender's agent address. Message content is never written to
the logs. Secrets are kept in `.env`, which git ignores. Do not paste other people's private information without a
good reason.
