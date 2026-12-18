# Manual steps (things only you can do)

These need your accounts, keys or approval. Nothing here has been done for you.

1. **Get an ASI:One API key** on asi1.ai. Put it in `.env` as `ASI1_API_KEY`. Never paste it into a chat or commit it.
2. **Choose a seed phrase** and put it in `.env` as `AGENT_SEED_PHRASE`. It fixes the agent's address. Keep it secret.
3. **Run a real-model check:** `python scripts/local_acp_e2e.py --real`. Read `docs/e2e_real_transcript.json` and
   check that the prompts behave well with the real model. Tune `lango_agent/prompts.py` if they do not.
4. **Start the agent** (`python agent.py`) and connect the mailbox through the Agent inspector link. See
   START_HERE.md, step 6.
5. **Check in Agentverse** that the agent is listed and active, its README shows, and the Chat Protocol is listed.
6. **Test in ASI:One:** run docs/DEMO.md. Check that the cards render, that form submissions work (field values must
   arrive), and whether reminder messages appear in the chat. Write the results in docs/TEST_REPORT.md.
7. **Keep it running** for reminders. Reminders are only sent while `python agent.py` runs. For an always-on agent,
   host it on a server. That may cost money, so it has not been set up.
8. **Read the official hackpack and submission rules** (fetch.ai / innovationlab.fetch.ai). Add any badge or field
   they require, such as a hackathon badge. These could not be read from the build environment.
9. **Decide about the GitHub repository.** It is local only right now, on branch `feature/fetch-ai-agent`. Create a
   remote and push only when you are ready. Make it public only if the rules require it.
10. **Record the demo video** and fill in the placeholders in docs/SUBMISSION.md. Submit when you are happy with it.
