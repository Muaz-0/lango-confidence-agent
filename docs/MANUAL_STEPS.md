# Manual steps (things only you can do)

These need your accounts, keys or approval. Nothing here has been done for you.

1. **Get an ASI:One API key** on asi1.ai. Put it in `.env` as `ASI1_API_KEY`. Never paste it into a chat or commit it.
2. **Choose a seed phrase** and put it in `.env` as `AGENT_SEED_PHRASE`. It fixes the agent's address. Keep it secret.
3. **Run the readiness check:** `python scripts/preflight.py`. It makes two tiny real ASI:One calls with your key
   and tells you what is missing.
4. **Run a real-model check:** `python scripts/local_acp_e2e.py --real`. Read `docs/e2e_real_transcript.json` and
   check that the prompts behave well with the real model. Tune `lango_agent/prompts.py` if they do not.
5. **Start the agent** (`python agent.py`) and connect the mailbox through the Agent inspector link. See
   START_HERE.md, step 6.
6. **Check in Agentverse** that the agent is listed and active, its README shows, and the Chat Protocol is listed.
7. **Test in ASI:One:** run docs/DEMO.md. Check that the cards render, that form submissions work (field values must
   arrive), and whether reminder messages appear in the chat. Send a .txt file and check that it is read. Ask a
   second person to chat with the agent: the Terminal log shows `chat message from <tag>`, and the two of you must
   have different tags. If you share one tag, stop and report it, because your missions would mix. Write the
   results in docs/TEST_REPORT.md.
8. **Keep it running** for reminders. Reminders are only sent while `python agent.py` runs. For an always-on agent,
   host it on a server. That may cost money, so it has not been set up.
9. **Read the official hackpack and submission rules** (fetch.ai / innovationlab.fetch.ai). Add any badge or field
   they require, such as a hackathon badge. These could not be read from the build environment.
10. **GitHub repository:** https://github.com/Muaz-0/lango-confidence-agent (public). Never commit `.env` or
   `private_keys.json`; `.gitignore` already excludes them.
11. **Record the demo video** and fill in the placeholders in docs/SUBMISSION.md. Submit when you are happy with it.
