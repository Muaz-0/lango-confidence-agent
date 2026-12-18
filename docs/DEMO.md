# Demo script (about 4 minutes)

Setup: the agent is running (`python agent.py`) and connected through its mailbox. Open the chat in ASI:One or on the
Agentverse agent page. Use a fresh mission (say `new mission` if needed).

**0:00 · The problem (15 s).** "Important conversations go badly because we rehearse them in our heads, not out loud,
and get no honest feedback. Lango prepares you, simulates the other person, and coaches you afterwards."

**0:15 · Describe the situation (30 s).** Paste:
> I have a client call on Monday with Sarah, our client's project director. Our project is three weeks late because
> their API access came late, and I need to negotiate a new deadline of 15 January without losing their trust.

Point out: the mission ID; any follow-up questions (at most two); the review card with the text below it.

**0:45 · Add real context (20 s).** Paste:
> From: Sarah Lee — Subject: Atlas timeline. Hi, I need a date, not a range. Why were we not told earlier? Our
> launch depends on this. Regards, Sarah

**1:05 · Preparation (40 s).** Click **Build my preparation**, or say `prepare`. Scroll through the opening line,
three talking points, questions she may ask, objections with answers and the closing. Point out the profile at the
bottom: it quotes Sarah's own words as evidence and is labelled as an AI-generated simulation profile.

**1:45 · Practice (60 s).** Click **Practice this conversation**. Answer 2–3 times. Make one answer deliberately
vague ("maybe sometime in January, I think"). Point out: Sarah pushes back, and there are no tips or scores during
practice.

**2:45 · Coaching (40 s).** Click **End practice and get feedback**. Show the three top improvements, the
"You said → Better" rewrite of the vague answer, the rubric with quoted evidence, the text measurements table
(hedging words per 100 words), and the disclaimer that this is not a confidence measurement.

**3:25 · Second attempt (optional, 20 s).** Click **Practice again**. Sarah asks different questions. Answer
concretely, end, and show the before/after table.

**3:45 · Schedule (15 s).** Say `schedule 2026-12-21 10:00 Europe/London`, then click **Confirm reminders**. Point
out: reminders are proposed first, and Lango only reports delivery when it is verified.

**4:00 · Close.** "Prepare, practice, improve, and walk in ready."

Backup if the live model is slow: show `docs/e2e_mock_transcript.json` (local run over the Chat Protocol with a mock
model). Label it as a mock run.
