# Research notes: verified vs not verified

## Verified (from installed SDK source and official fetchai GitHub examples)

- Chat Protocol: `uagents_core.contrib.protocols.chat`, spec `AgentChatProtocol` v0.3.0. A `ChatMessage` is answered
  with a `ChatAcknowledgement`. Content types: text, resource, metadata, start/end session, start/end stream.
- Cards: `uagents_core.contrib.protocols.chat.cards` (card protocol version 1). Kinds are form, review, detail,
  carousel and custom. `create_card_content` builds a card and `extract_card_response` reads one. Responses carry
  `selection` (JSON), `text` and `cancelled`.
- The official example (fetchai/innovation-lab-examples, `deploy-agent-on-av`) uses an OpenAI-compatible client at
  `https://api.asi1.ai/v1` with `model="asi1"`, an `Agent(..., mailbox=True)`, a
  `Protocol(spec=chat_protocol_spec)`, and `agent.include(protocol, publish_manifest=True)`. The README uses the
  badges `tag:innovationlab` and `tag:asi1-llm-agent`.
- The uagents runtime prints an "Agent inspector available at …" link, which is used to connect the mailbox.

## Not verified (sources unreachable from the build container: DNS failure or proxy block)

- The Merry Shipmas 2026 hackpack: submission rules, required badges or tags, deadlines.
- The current ASI:One model list and rate limits. The code uses `asi1`, which can be changed with `ASI1_MODEL`.
- How ASI:One renders cards, and whether form field values arrive merged into `selection`.
- Whether ASI:One shows messages that an agent sends on its own (reminders). The SDK lets an agent send to any
  address, and `ctx.send` reports the transport result. But whether an ASI:One user sees a message the agent starts
  is not documented in any source reachable from the build container. The design therefore does not depend on it:
  1. **Supported now:** each confirmed reminder comes with pre-filled Google Calendar and Outlook "add event"
     links, so the user's own calendar does the reminding.
  2. **Supported now:** due reminders are shown at the top of the agent's next reply.
  3. **Best effort:** the agent also sends the reminder itself, marks it `send_attempted`, and marks it
     `acknowledged` only when a `ChatAcknowledgement` for that message arrives from the same user.
- Whether each ASI:One user reaches the agent from a distinct sender address. All per-user data is keyed by the
  sender address, so this is the first thing to check in manual validation (see MANUAL_STEPS.md).
- Whether attachments sent in ASI:One can be downloaded with the agent identity through
  `uagents_core.storage.ExternalStorage`, as the SDK provides.
- How ASI:One discovery ranks agents.

## P1 / P2: researched only, not implemented

The P0 had to work first, and the vendor documentation could not be reached from the build container. So these are
design notes only. Nothing here is implemented or claimed.

- **Voice practice (Azure AI Speech: speech-to-text, text-to-speech).** You would speak your answers, and Lango
  would answer in a synthetic voice. This would need an Azure subscription and key (it may cost money) and explicit
  user consent before each recording, with no hidden or automatic recording. Audio metrics such as pace (words per
  minute) and pauses could only be reported from real audio timestamps. Never clone a real person's voice. The Chat
  Protocol `ResourceContent` would carry the audio. The agent currently refuses audio politely.
- **Pronunciation assessment (Azure).** Possible as a P2 add-on. It would be labelled as pronunciation scoring,
  never as a confidence score.
- **Video / avatar.** P2. Not planned without a clear consent and safety design.
- **Real connectors (Gmail, Outlook, calendars, Slack, Teams).** Each one would be a `Connector` class using OAuth
  that the user grants. None exist. Calendar invitations or emails would be sent only with explicit approval for each
  action.
