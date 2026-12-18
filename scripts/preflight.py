"""Readiness check before running the agent for real.  Run:  python scripts/preflight.py

Prints PASS / WARN / FAIL for each item. If ASI1_API_KEY is set it makes TWO tiny real ASI:One requests
(a plain reply and a JSON reply) so you know the key, model name and JSON output work. Nothing else is sent.
"""
import json
import os
import sqlite3
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from dotenv import load_dotenv  # noqa: E402

load_dotenv(ROOT / ".env")
results = []


def report(level, name, detail=""):
    results.append(level)
    print(f"{level:4} {name}" + (f": {detail}" if detail else ""), flush=True)


# 1. settings
report("PASS" if sys.version_info >= (3, 10) else "FAIL", "Python version", sys.version.split()[0])
report("PASS" if (ROOT / ".env").exists() else "WARN", ".env file", "found" if (ROOT / ".env").exists()
       else "missing: copy .env.example to .env (START_HERE.md, step 3)")
key = os.getenv("ASI1_API_KEY", "").strip()
seed = os.getenv("AGENT_SEED_PHRASE", "").strip()
report("PASS" if key else "FAIL", "ASI1_API_KEY", "set" if key else "not set: the agent cannot coach without it")
report("PASS" if len(seed.split()) >= 6 else ("WARN" if seed else "FAIL"), "AGENT_SEED_PHRASE",
       "set" if len(seed.split()) >= 6 else ("set but short: use a long private sentence" if seed else
                                             "not set: the agent address would change every run"))
readme = (ROOT / "README.md").read_text()
report("PASS" if "tag:innovationlab" in readme and "tag:asi1-llm-agent" in readme else "WARN", "README badges")

# 2. database
db = os.getenv("LANGO_DB_PATH", str(ROOT / "lango.db"))
try:
    sqlite3.connect(db).execute("PRAGMA quick_check").connection.close()
    report("PASS", "Database writable", db)
except sqlite3.Error as e:
    report("FAIL", "Database writable", str(e))

# 3. agent builds (does not start it)
try:
    import agent as lango  # noqa: E402
    from uagents_core.contrib.protocols.chat import chat_protocol_spec
    ok = lango.protocol.digest in lango.agent.protocols and lango.protocol.spec.name == chat_protocol_spec.name
    report("PASS" if ok else "FAIL", "Agent + Chat Protocol", f"address {lango.agent.address}")
except Exception as e:  # noqa: BLE001
    report("FAIL", "Agent + Chat Protocol", f"{type(e).__name__}: {e}")

# 4. network to Agentverse (needed for the mailbox)
import httpx  # noqa: E402

try:
    code = httpx.get("https://agentverse.ai", timeout=10, follow_redirects=True).status_code
    report("PASS" if code < 500 else "WARN", "Agentverse reachable", f"HTTP {code}")
except httpx.HTTPError as e:
    report("FAIL", "Agentverse reachable", f"{type(e).__name__}: check your internet connection")

# 5. real ASI:One calls (only with a key)
if key:
    from lango_agent.llm import ASI1Client, LLMError, parse_json

    c = ASI1Client()
    try:
        t = time.time()
        out = c.complete("Reply with the single word OK.", [{"role": "user", "content": "Say OK."}], max_tokens=10)
        report("PASS", f"ASI:One reply (model {c.model})", f"{out[:40]!r} in {time.time() - t:.1f}s")
        t = time.time()
        data = parse_json(c.complete('Return JSON {"ok": true, "items": ["a", "b"]}.',
                                     [{"role": "user", "content": "Return it now."}], json_mode=True, max_tokens=60))
        report("PASS" if data.get("ok") is True else "WARN", "ASI:One JSON reply",
               f"{json.dumps(data)[:60]} in {time.time() - t:.1f}s")
    except LLMError as e:
        report("FAIL", f"ASI:One (model {c.model})", str(e))
else:
    report("SKIP", "Real ASI:One calls", "no ASI1_API_KEY")

print("\nResult:", "NOT READY" if "FAIL" in results else "READY TO START (then connect the mailbox: START_HERE.md, step 6)")
sys.exit(1 if "FAIL" in results else 0)
