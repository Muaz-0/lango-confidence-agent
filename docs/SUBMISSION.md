# Submission draft: Lango Confidence Agent

> Draft only. Not submitted. Check the official Merry Shipmas 2026 / hackpack requirements first: they could not be
> read from the build environment (see RESEARCH.md).

**One line:** An ASI:One agent that prepares you for a difficult conversation, lets you rehearse it with a realistic
simulation of the other person, and coaches you afterwards with transparent, evidence-quoted feedback.

**Problem.** People go into high-stakes conversations unprepared: delayed-deadline calls with clients, salary talks,
difficult feedback. Generic advice ignores the actual person and situation, and nobody gives honest feedback on a
rehearsal.

**Solution.** Lango Confidence Agent turns one chat into a full preparation loop:
1. It understands the situation, asking only what is missing.
2. It reads the emails or notes the user pastes and builds an evidence-based profile of the other person, quoting
   them.
3. It produces a 10-part preparation package.
4. It plays the other person in an adaptive roleplay, with no feedback during practice.
5. It coaches afterwards with a 10-criterion rubric and open text measurements.
6. It runs a second attempt with new questions and a before/after comparison.
7. It schedules practice reminders that the user confirms, moves or cancels.
8. It compares a real transcript with the practice.

**Fetch.ai stack.**
- A uAgent (uagents 0.27) using the official Agent Chat Protocol, with the manifest published.
- An Agentverse mailbox, and a README with the Innovation Lab and ASI1 badges.
- ASI:One interactive cards (form and review), each with a full text fallback.
- ASI:One (`asi1`) as the only language model.
- Reminders sent as agent-to-user chat messages, with delivery tracked through Chat Protocol acknowledgements.

**Honesty by design.**
- Never claims to measure confidence.
- No fake voice metrics.
- Profiles are labelled as AI-generated and give their evidence.
- No invented access to Gmail, Slack or other platforms.
- A reminder is called "delivered" only after an acknowledgement.

**Built with:** Python, uagents, uagents-core, SQLite, httpx, ASI:One API.

**Agent address:** `<fill in after first run with your seed>`
**Agentverse profile:** `<fill in>`
**Demo video:** `<fill in>`
**Repository:** `<fill in; private until you approve publishing>`
