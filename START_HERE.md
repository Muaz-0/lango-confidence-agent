# Start here (Mac, no programming needed)

This guide gets Lango Confidence Agent running on your Mac and connected to ASI:One. It takes about 20 minutes. You
will copy and paste a few commands into the **Terminal** app.

## What you need

- A Mac with internet access.
- An **ASI:One account** at <https://asi1.ai>, to get an API key.
- An **Agentverse account** at <https://agentverse.ai> (free sign-up), so ASI:One can find your agent.

## Step 1: Open Terminal and check Python

Press `⌘ + Space`, type **Terminal**, then press Enter. Paste this and press Enter:

```bash
python3 --version
```

If it shows `Python 3.10` or newer, continue to step 2. If not, install Python from <https://www.python.org/downloads/>
(click the big yellow button, open the file, and follow the installer). Then close and reopen Terminal.

## Step 2: Get the project and install it

Put the `lango-confidence-agent` folder in your home folder. Then paste these lines one at a time:

```bash
cd ~/lango-confidence-agent
```

```bash
python3 -m venv .venv
```

```bash
source .venv/bin/activate
```

```bash
pip install -r requirements.txt
```

The last command downloads the building blocks. It takes a minute or two.

## Step 3: Add your keys

1. Copy the example settings file:

   ```bash
   cp .env.example .env
   ```

2. Open it:

   ```bash
   open -e .env
   ```

   This opens TextEdit.
3. After `ASI1_API_KEY=`, paste your key. Find it on asi1.ai under your profile → **API keys** → create key.
4. After `AGENT_SEED_PHRASE=`, type a long private sentence that only you know, for example
   `my blue lamp sings to forty quiet owls in winter`. This keeps your agent's address the same every time. **Never
   share it.**
5. Save (`⌘ + S`) and close.

The `.env` file stays on your Mac. It is never uploaded to GitHub.

## Step 4: Check that everything is ready

```bash
python scripts/preflight.py
```

Each line says PASS, WARN or FAIL. It checks your settings and makes two tiny test requests to ASI:One with
your key. Fix any FAIL line first; the table at the bottom of this page helps. When it says **READY TO START**,
continue. (Optional: `python -m pytest -q` runs the 75 offline checks.)

## Step 5: Start the agent

```bash
python agent.py
```

You will see lines like:

```
Lango Confidence Agent address: agent1q...
Agent inspector available at https://agentverse.ai/inspect/?uri=...
```

Keep this Terminal window open. The agent only works while it is running, and reminders are only sent while it runs.

## Step 6: Connect it to Agentverse (one time)

1. Hold `⌘` and click the **Agent inspector** link in Terminal. It opens in your browser.
2. Sign in to Agentverse, then click **Connect** → **Mailbox** → **Finish**.
3. In Agentverse, open **Agents**. "lango-confidence-agent" should be listed and shown as active. The README becomes
   its public description.

## Step 7: Talk to it in ASI:One

1. Go to <https://asi1.ai> and start a chat.
2. Ask something like *"Find the Lango Confidence Agent to help me prepare for a difficult client call"*, or open the
   agent's page in Agentverse and choose **Chat with agent**.
3. Follow the demo in `docs/DEMO.md`.

New agents can take some time before ASI:One search shows them. Chatting from the Agentverse page works straight away.

## To stop or restart

- **Stop:** click the Terminal window and press `Ctrl + C`.
- **Start again later:** open Terminal and run these, one at a time:

  ```bash
  cd ~/lango-confidence-agent
  ```

  ```bash
  source .venv/bin/activate
  ```

  ```bash
  python agent.py
  ```

## If something goes wrong

| You see | Do this |
|---|---|
| `ASI1_API_KEY is not set` | Do step 3 again and make sure you saved `.env`. |
| `ASI:One rejected the API key (401)` | The key is wrong or deleted. Create a new one on asi1.ai. |
| `rate limit (429)` | Wait one minute and try again. |
| `does not accept the model` | In `.env`, set `ASI1_MODEL=asi1-mini` (or a model name shown in your asi1.ai account) and try again. |
| `FAIL Agentverse reachable` | Check your internet connection. |
| `Failed to connect to mailbox server` | Check your internet, then do step 6 again. |
| `command not found: python` | Run `source .venv/bin/activate` first. |
| The agent address changed | `AGENT_SEED_PHRASE` is missing or changed in `.env`. |
