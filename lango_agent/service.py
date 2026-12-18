"""Lango Confidence Agent core: missions, preparation, roleplay, evaluation, schedules.

Deterministic code owns state, validation, routing and numbers. The LLM is used only for: understanding the
user's description, the persona, the preparation package, in-character roleplay lines, the evaluation and the
real-conversation comparison. Each user message causes at most one LLM call (two for 'prepare' with evidence)."""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone

from . import cards, metrics, prompts
from .context_bridge import ContextError, PastedTextConnector, add_context, classify
from .llm import LLM, LLMError, parse_json
from .schedule import ScheduleError, build_schedule, parse_event
from .store import InvalidState, Store

REQUIRED = ["topic", "counterpart", "relationship", "desired_outcome", "situation"]
OPTIONAL = ["concerns", "can_offer"]
ASK = {
    "topic": "What is the conversation about?",
    "counterpart": "Who will you be talking to (their role, and name if you like)?",
    "relationship": "What is your relationship with them (for example a long-term client, a new manager)?",
    "desired_outcome": "What result do you want from the conversation?",
    "situation": "What has happened so far, and what are the key facts?",
}
END_WORDS = {"end", "/end", "end practice", "end simulation", "stop practice", "stop simulation", "finish practice"}
MAX_TURNS = 40
MAX_USER_CHARS = 4000
COACH_LEAK = re.compile(r"^\s*(\(|\[)?\s*(feedback|tip|note|coach|score|suggestion|better phrasing|correction)\b",
                        re.I)

HELP = """**Lango Confidence Agent** helps you prepare for an important conversation, practice it with a realistic
AI simulation of the other person, and get coaching afterwards.

Start by describing the conversation, for example: *"I have a client call tomorrow. Our project is delayed and I
need to negotiate a new deadline without losing their trust."*

Commands (type them any time):
- `prepare`: build your preparation package
- `revise <what to change>`: rewrite the package with your note
- `practice`: start a practice conversation; `end` finishes it and gives feedback
- `schedule 2026-12-19 10:00 Europe/London`: plan practice reminders
- `reminders`, `confirm reminders`, `cancel reminder R-XXXX`, `move reminder R-XXXX 2026-12-19 09:00`
- `compare` followed by a real transcript with speaker labels (`Me: ...`, `Client: ...`)
- `status`, `missions`, `switch M-XXXX`, `new mission`, `help`

Paste emails, message excerpts or notes at any time; Lango uses them as context. Lango only knows what you share."""


def fill(template: str, **kw) -> str:
    for k, v in kw.items():
        template = template.replace("{" + k + "}", v if isinstance(v, str) else json.dumps(v, ensure_ascii=False))
    return template


def reply(text: str, card=None) -> dict:
    return {"text": text, "card": card}


def bullets(items, fmt=lambda x: x) -> str:
    return "\n".join(f"- {fmt(i)}" for i in items if i)


class LangoService:
    def __init__(self, store: Store, llm: LLM, clock=lambda: datetime.now(timezone.utc)):
        self.store, self.llm, self.clock = store, llm, clock

    # ------------------------------------------------------------------ LLM helpers
    def _json(self, system: str, user_text: str, max_tokens=1500) -> dict:
        return parse_json(self.llm.complete(system, [{"role": "user", "content": user_text}], json_mode=True,
                                            max_tokens=max_tokens, temperature=0.3))

    @staticmethod
    def _mission_brief(m: dict) -> str:
        return json.dumps({k: v for k, v in m["fields"].items() if v}, ensure_ascii=False)

    # ------------------------------------------------------------------ 1. understand
    def create_mission(self, user: str, description: str) -> tuple[dict, list[str]]:
        m = self.store.create_mission(user, {"fields": {k: "" for k in REQUIRED + OPTIONAL + ["event_when"]},
                                             "facts": [], "conflicts": [], "context": [], "attempts": []})
        return self.update_mission_context(user, m, description)

    def update_mission_context(self, user: str, m: dict, text: str, fields: dict | None = None) -> tuple[dict, list[str]]:
        """Merges new information. `fields` (from a form card) are applied directly with no model call."""
        notes: list[str] = []
        if fields:
            for k, v in fields.items():
                if k in m["fields"] and isinstance(v, str) and v.strip():
                    m["fields"][k] = v.strip()[:1000]
        if text:
            is_material = len(text) > 400 or classify(text) in ("email", "transcript")
            if is_material:
                try:
                    item = add_context(m, PastedTextConnector().load(text))
                    notes.append(f"Saved your {item['kind']} as context"
                                 + (" (shortened to fit)" if item["truncated"] else "") + ".")
                except ContextError as e:
                    notes.append(str(e))
            try:
                data = self._json(fill(prompts.INTAKE, existing=self._mission_brief(m)),
                                  ("Pasted material from the user:\n" if is_material else "") + text[:MAX_USER_CHARS])
                for k, v in (data.get("fields") or {}).items():
                    if k in m["fields"] and isinstance(v, str) and v.strip():
                        m["fields"][k] = v.strip()[:1000]
                for f in data.get("facts") or []:
                    if isinstance(f, dict) and f.get("text"):
                        status = "confirmed" if f.get("status") == "confirmed" else "inferred"
                        m["facts"].append({"text": str(f["text"])[:300], "status": status})
                m["conflicts"] = [str(c)[:300] for c in data.get("conflicts") or []][:5]
            except LLMError as e:
                if not is_material and not any(m["fields"].values()):
                    m["fields"]["situation"] = text[:1000]
                    m["fields"]["topic"] = text.split(".")[0][:200]
                notes.append(f"(The AI coach is unavailable: {e} Details were saved as you wrote them.)")
        m["facts"] = m["facts"][-30:]
        status = "ready" if not self.missing(m) and m["status"] == "intake" else m["status"]
        return self.store.save_mission(user, m, status), notes

    @staticmethod
    def missing(m: dict) -> list[str]:
        return [k for k in REQUIRED if not m["fields"].get(k)]

    # ------------------------------------------------------------------ 2. persona + preparation
    def build_communication_persona(self, user: str, m: dict) -> dict:
        evidence = [c for c in m.get("context", []) if c["kind"] in ("email", "transcript", "notes")]
        who = m["fields"].get("counterpart") or "the other person"
        if not evidence:
            persona = {
                "basis": "description_only",
                "label": "AI-generated simulation profile",
                "note": f"No emails or messages from {who} were shared, so their communication style is unknown. "
                        "The simulation uses a neutral professional style and the concerns you described.",
                "formality": "unknown", "directness": "unknown", "response_length": "unknown",
                "detail_preference": "unknown", "main_concerns": [], "previous_objections": [],
                "important_topics": [], "likely_questions": [], "evidence": [],
            }
        else:
            text = "\n---\n".join(f"[{c['kind']}]\n{c['text']}" for c in evidence)[:20000]
            persona = self._json(fill(prompts.PERSONA, counterpart=who, mission=self._mission_brief(m), evidence=text),
                                  "Build the simulation profile now.")
            persona = {k: persona.get(k, "unknown") for k in ("formality", "directness", "response_length",
                                                              "detail_preference")} | {
                k: [str(x)[:200] for x in (persona.get(k) or [])][:6]
                for k in ("main_concerns", "previous_objections", "important_topics", "likely_questions")
            } | {"evidence": [e for e in (persona.get("evidence") or []) if isinstance(e, dict)][:8],
                 "basis": f"{len(evidence)} context item(s)", "label": "AI-generated simulation profile"}
        m["persona"] = persona
        self.store.save_mission(user, m)
        return persona

    def generate_preparation_pack(self, user: str, m: dict, note: str = "") -> dict:
        p = self._json(fill(prompts.PREP, mission=self._mission_brief(m),
                            facts=[f for f in m["facts"] if f["status"] == "confirmed"][:15],
                            persona=m.get("persona", {})) + (f"\nUser's revision request: {note}" if note else ""),
                       "Write the package now.", max_tokens=2200)
        need = ["objective", "summary", "opening", "talking_points", "questions_to_ask", "questions_they_may_ask",
                "objections", "vocabulary", "closing"]
        if any(not p.get(k) for k in need):
            raise LLMError("The preparation package came back incomplete. Please say 'prepare' again.")
        p["talking_points"] = [str(x) for x in p["talking_points"]][:3]
        p["objections"] = [o for o in p["objections"] if isinstance(o, dict) and o.get("objection")][:5]
        p["vocabulary"] = [v for v in p["vocabulary"] if isinstance(v, dict) and v.get("expression")][:8]
        m["prep"], m["prep_confirmed"] = p, False
        self.store.save_mission(user, m, "prepared")
        return p

    # ------------------------------------------------------------------ 3. practice
    def _roleplay_system(self, m: dict, attempt: int) -> str:
        variation = ""
        if attempt > 1:
            before = [t["text"] for a in m["attempts"] for t in a["transcript"] if t["role"] == "them"]
            variation = (f"- This is practice attempt {attempt}. Do not replay the earlier conversation. Ask at least two "
                         f"questions and one objection you did not use before. Earlier lines you said: {before[-12:]}")
        return fill(prompts.ROLEPLAY, counterpart=m["fields"].get("counterpart") or "the other person",
                    mission=self._mission_brief(m), persona=m.get("persona", {}), variation=variation)

    @staticmethod
    def _in_character(text: str, counterpart: str) -> str:
        """Removes any coaching that leaked into a roleplay line, and a leading 'Name:' tag."""
        lines = [l for l in text.strip().splitlines() if l.strip() and not COACH_LEAK.match(l)]
        out = " ".join(lines).strip().strip('"')
        names = [re.escape(n) for n in (counterpart, counterpart.split(",")[0], (counterpart.split() or [""])[0]) if n]
        out = re.sub(rf"^\s*({'|'.join(names + ['client', 'them', 'counterpart'])})\s*:\s*", "", out, flags=re.I)
        return out or "Sorry, could you say that again?"

    def _roleplay(self, m: dict, sim: dict) -> str:
        msgs = [{"role": "assistant" if t["role"] == "them" else "user", "content": t["text"]}
                for t in sim["transcript"][-20:]]
        if not msgs or msgs[0]["role"] == "assistant":
            msgs.insert(0, {"role": "user", "content": "(The conversation starts now.)"})
        raw = self.llm.complete(self._roleplay_system(m, sim["attempt"]), msgs, max_tokens=300, temperature=0.8)
        return self._in_character(raw, m["fields"].get("counterpart", ""))

    def start_simulation(self, user: str, m: dict) -> str:
        if m["status"] not in ("prepared", "evaluated"):
            raise InvalidState("Build your preparation first: say 'prepare'.")
        if "persona" not in m:
            self.build_communication_persona(user, m)
        sim = {"attempt": len(m["attempts"]) + 1, "transcript": [], "started": self.clock().isoformat()}
        line = self._roleplay(m, sim)
        sim["transcript"].append({"role": "them", "text": line})
        m["sim"], m["prep_confirmed"] = sim, True
        self.store.save_mission(user, m, "simulating")
        return line

    def process_simulation_turn(self, user: str, m: dict, text: str) -> str:
        if m["status"] != "simulating":
            raise InvalidState("No practice is running. Say 'practice' to start one.")
        sim = m["sim"]
        sim["transcript"].append({"role": "user", "text": text[:MAX_USER_CHARS]})
        try:
            line = self._roleplay(m, sim)
        except LLMError:
            sim["transcript"].pop()
            raise
        sim["transcript"].append({"role": "them", "text": line})
        self.store.save_mission(user, m)
        return line

    def end_simulation(self, user: str, m: dict) -> dict:
        if m["status"] != "simulating":
            raise InvalidState("No practice is running.")
        attempt = {**m.pop("sim"), "ended": self.clock().isoformat()}
        if not any(t["role"] == "user" for t in attempt["transcript"]):
            self.store.save_mission(user, m, "evaluated" if m["attempts"] else "prepared")
            raise InvalidState("Practice stopped. You did not reply, so there is nothing to evaluate. "
                               "Say **practice** to start again.")
        m["attempts"].append(attempt)
        return attempt

    # ------------------------------------------------------------------ 4. coach
    def evaluate_simulation(self, user: str, m: dict, attempt: dict) -> dict:
        who = m["fields"].get("counterpart") or "OTHER"
        convo = "\n".join(f"{'USER' if t['role'] == 'user' else 'OTHER (' + who + ')'}: {t['text']}"
                          for t in attempt["transcript"])
        if len(convo) > 24000:
            convo = convo[:4000] + "\n[... middle of a long conversation omitted ...]\n" + convo[-20000:]
        crit = "\n".join(f"- {k}: {v}" for k, v in metrics.RUBRIC.items())
        data = self._json(fill(prompts.EVALUATE, criteria=crit, goal=m["fields"].get("desired_outcome", ""),
                               mission=self._mission_brief(m)), convo, max_tokens=2500)
        rubric = metrics.clean_rubric(data.get("rubric") or {})
        if len(rubric) < 5:
            raise LLMError("The evaluation came back incomplete. Say 'evaluate' to try again.")
        ev = {
            "rubric": rubric,
            "summary": metrics.rubric_summary(rubric),
            "metrics": metrics.text_metrics([t["text"] for t in attempt["transcript"] if t["role"] == "user"]),
            **{k: [x for x in (data.get(k) or []) if x][:5] for k in
               ("did_well", "weakened", "top_improvements", "examples", "questions_you_should_have_asked", "exercises")},
            "goal_progress": str(data.get("goal_progress", ""))[:400],
        }
        attempt["evaluation"] = ev
        self.store.save_mission(user, m, "evaluated")
        return ev

    def create_improvement_plan(self, user: str, m: dict) -> dict:
        """Deterministic: combines the latest evaluation with the trend across attempts. No model call."""
        evals = [a["evaluation"] for a in m["attempts"] if a.get("evaluation")]
        if not evals:
            raise InvalidState("Practice and finish one conversation first.")
        last = evals[-1]
        weakest = sorted(last["rubric"].items(), key=lambda kv: kv[1]["score"])[:3]
        plan = {
            "focus": last["top_improvements"][:3],
            "weakest_criteria": [{"criterion": metrics.RUBRIC[k], "score": v["score"]} for k, v in weakest],
            "exercises": last["exercises"][:3],
            "attempts": len(evals),
            "comparison": metrics.compare(evals[-2], last) if len(evals) >= 2 else [],
        }
        m["plan"] = plan
        self.store.save_mission(user, m)
        return plan

    # ------------------------------------------------------------------ 5. schedule
    def generate_training_schedule(self, user: str, m: dict, date_s: str, time_s: str, tz_s: str) -> list[dict]:
        event = parse_event(date_s, time_s, tz_s)
        p = m.get("prep") or {}
        slots = build_schedule(event, self.clock(), points=p.get("talking_points") or [m["fields"].get("desired_outcome", "")],
                               questions=p.get("questions_they_may_ask") or [])
        m["event"] = {"local": event.isoformat(), "timezone": tz_s}
        self.store.save_mission(user, m)
        saved = self.store.replace_reminders(user, m["id"], slots)
        local = {s["scheduled_utc"]: s["local"] for s in slots}
        return [{**r, "local": local.get(r["scheduled_utc"], r["scheduled_utc"])} for r in saved if r["status"] == "proposed"]

    # ------------------------------------------------------------------ 6. real conversation
    @staticmethod
    def speaker_labels(transcript: str) -> list[str]:
        labels = re.findall(r"^\s*([A-Za-z][\w .'-]{0,30}):\s+\S", transcript, re.M)
        return list(dict.fromkeys(l.strip() for l in labels))

    def compare_real_transcript(self, user: str, m: dict, transcript: str, me: str) -> dict:
        labels = self.speaker_labels(transcript)
        if me not in labels:
            raise ContextError(f"'{me}' is not one of the speakers I found: {', '.join(labels) or 'none'}.")
        lines = re.findall(r"^\s*([A-Za-z][\w .'-]{0,30}):\s+(.+)$", transcript, re.M)
        labelled = "\n".join(f"{'USER' if s.strip() == me else 'OTHER'}: {t}" for s, t in lines)[:24000]
        practiced = [t["text"] for a in m["attempts"] for t in a["transcript"] if t["role"] == "them"][-20:]
        data = self._json(fill(prompts.COMPARE_REAL, goal=m["fields"].get("desired_outcome", ""),
                               prep=m.get("prep", {}), practiced=practiced), labelled, max_tokens=2200)
        user_lines = [t for s, t in lines if s.strip() == me]
        result = {**data, "user_metrics": metrics.text_metrics(user_lines),
                  "practice_metrics": next((a["evaluation"]["metrics"] for a in reversed(m["attempts"])
                                            if a.get("evaluation")), None),
                  "speaker_mapping": {l: ("USER" if l == me else "OTHER") for l in labels}}
        m["real_comparison"] = result
        m.pop("pending_transcript", None)
        self.store.save_mission(user, m)
        return result

    # ------------------------------------------------------------------ formatting
    @staticmethod
    def format_prep(m: dict) -> str:
        p, per = m["prep"], m.get("persona", {})
        obj = "\n".join(f"- **{o['objection']}**\n  → {o.get('answer', '')}" for o in p["objections"])
        voc = bullets(p["vocabulary"], lambda v: f"*{v['expression']}*: {v.get('use', '')}")
        prof = per.get("note") or ", ".join(f"{k.replace('_', ' ')}: {per.get(k)}" for k in
                                            ("formality", "directness", "response_length", "detail_preference"))
        ev = bullets(per.get("evidence", [])[:4], lambda e: f"{e.get('trait')}: “{e.get('quote')}”")
        return (f"## Preparation package ({m['id']})\n**Objective:** {p['objective']}\n\n**Situation:** {p['summary']}\n\n"
                f"**Opening:** “{p['opening']}”\n\n**Three talking points**\n{bullets(p['talking_points'])}\n\n"
                f"**Questions to ask**\n{bullets(p['questions_to_ask'])}\n\n"
                f"**Questions they may ask**\n{bullets(p['questions_they_may_ask'])}\n\n**Likely objections**\n{obj}\n\n"
                f"**Useful expressions**\n{voc}\n\n**Closing:** “{p['closing']}”\n\n"
                f"*{per.get('label', 'AI-generated simulation profile')} of {m['fields'].get('counterpart')}: {prof}*"
                + (f"\n{ev}" if ev else "")
                + "\n\nSay **practice** to rehearse it, **revise <note>** to change it, or **schedule** to plan practice.")

    @staticmethod
    def format_evaluation(m: dict, ev: dict, plan: dict) -> str:
        s = ev["summary"]
        rub = "\n".join(f"| {metrics.RUBRIC[k]} | {v['score']}/5 | “{v['evidence'][:90]}” |" for k, v in ev["rubric"].items())
        ex = "\n".join(f"- You said: “{e.get('you_said', '')}”\n  Better: “{e.get('better', '')}”\n  Why: {e.get('why', '')}"
                       for e in ev["examples"] if isinstance(e, dict))
        met = "\n".join(f"| {metrics.METRIC_LABELS[k]} | {v} |" for k, v in ev["metrics"].items())
        out = (f"## Coaching report (attempt {len(m['attempts'])})\n"
               f"Communication {s['communication']}/5 · Language {s['language']}/5 · Overall {s['overall']}/5\n\n"
               f"**What you did well**\n{bullets(ev['did_well'])}\n\n**Where it weakened**\n{bullets(ev['weakened'])}\n\n"
               f"**Three highest-impact improvements**\n{bullets(ev['top_improvements'][:3])}\n\n"
               f"**From your answers**\n{ex}\n\n**Questions you could have asked**\n"
               f"{bullets(ev['questions_you_should_have_asked'])}\n\n**Exercises**\n{bullets(ev['exercises'])}\n\n"
               f"**Goal:** {ev['goal_progress']}\n\n| Rubric criterion | Score | Evidence |\n|---|---|---|\n{rub}\n\n"
               f"| Text measurement (your lines only) | Value |\n|---|---|\n{met}\n\n"
               "*Scores are a coaching rubric applied to your typed answers, not a measure of psychological confidence. "
               "There was no audio, so voice, pace and tone were not assessed.*")
        if plan["comparison"]:
            rows = "\n".join(f"| {r['metric']} | {r['first']} | {r['second']} | {r['change']:+} |" for r in plan["comparison"])
            out += (f"\n\n## First vs latest attempt (same rubric, same measurements)\n| Measure | Before | Now | Change |\n"
                    f"|---|---|---|---|\n{rows}\n\n*Different questions were used each time, so this compares skill, "
                    "not a memorised script.*")
        return out + "\n\nSay **practice** to try again, or **schedule** to plan your practice."

    def status_text(self, user: str, m: dict) -> str:
        rems = self.store.reminders(user, m["id"])
        miss = self.missing(m)
        return (f"**Mission {m['id']}** · status: {m['status']}\n"
                + bullets([f"{k.replace('_', ' ')}: {v}" for k, v in m["fields"].items() if v])
                + (f"\nStill needed: {', '.join(miss)}" if miss else "")
                + f"\nContext items: {len(m.get('context', []))} · Practice attempts: {len(m['attempts'])}"
                + f" · Reminders: {len([r for r in rems if r['status'] != 'cancelled'])}")

    @staticmethod
    def format_reminders(rems: list[dict]) -> str:
        if not rems:
            return "No reminders yet. Say `schedule YYYY-MM-DD HH:MM Area/City` to plan your practice."
        return "\n".join(f"- `{r['id']}` · {r.get('local') or r['scheduled_utc']} ({r['timezone']}) · {r['purpose']}"
                         f" · {r['status']} · delivery: {r['delivery']}" for r in rems)

    # ------------------------------------------------------------------ router
    def handle(self, user: str, text: str = "", selection: dict | None = None) -> list[dict]:
        """One inbound chat message (text and/or a card response) -> list of replies (text + optional card)."""
        text = (text or "").strip()
        sel = dict(selection or {})
        action = str(sel.pop("action", "")).strip()
        low = text.lower().strip(" .!")
        m = self.store.active_mission(user)
        try:
            return self._route(user, m, text, low, action, sel)
        except LLMError as e:
            return [reply(f"The AI coach could not complete that step: {e}")]
        except (InvalidState, ScheduleError, ContextError) as e:
            return [reply(str(e))]

    def _route(self, user, m, text, low, action, sel) -> list[dict]:
        # Practice mode: everything except 'end' goes to the simulated participant, with no feedback.
        if m and m["status"] == "simulating":
            if action == "end" or low in END_WORDS:
                return self._finish_practice(user, m)
            if not text:
                return [reply("(Practice is running. Reply to them, or say **end** to finish.)")]
            line = self.process_simulation_turn(user, m, text)
            if sum(1 for t in m["sim"]["transcript"] if t["role"] == "user") >= MAX_TURNS:
                return [reply(line)] + self._finish_practice(user, self.store.get_mission(user, m["id"]))
            return [reply(line)]

        if low in ("help", "/help", "?") or (not m and low in ("hi", "hello", "hey", "start", "")):
            return [reply(HELP)]
        if low in ("new mission", "new", "/new"):
            self.store.set_active(user, None)
            return [reply("New mission. Describe the conversation you want to prepare for.")]
        if low in ("missions", "list missions"):
            ms = self.store.list_missions(user)
            return [reply(bullets(ms, lambda x: f"`{x['id']}` · {x['status']} · {x['fields'].get('topic', '')[:80]}")
                          or "No missions yet.")]
        if low.startswith("switch "):
            target = self.store.get_mission(user, text.split()[1].upper())
            if not target:
                return [reply("I couldn't find that mission. Say `missions` to see yours.")]
            self.store.set_active(user, target["id"])
            return [reply(self.status_text(user, target))]

        if not m:
            if len(text.split()) < 4:
                return [reply("Describe the conversation you want to prepare for in a sentence or two: who it is "
                              "with, what it is about, and what you want from it. Say **help** for all commands.")]
            m, notes = self.create_mission(user, text)
            return self._after_intake(m, notes, first=True)

        if low == "status":
            return [reply(self.status_text(user, m))]
        if action == "intake" or action == "add_context":
            if action == "add_context":
                return [reply("Paste the email, message excerpt, notes or transcript, and I'll use it as context.")]
            m, notes = self.update_mission_context(user, m, "", fields={k: str(v) for k, v in sel.items()})
            return self._after_intake(m, notes)
        if action == "prepare" or low in ("prepare", "prepare me", "build my preparation"):
            return self._prepare(user, m)
        if low.startswith("revise "):
            if m["status"] not in ("prepared", "evaluated"):
                return [reply("There is no package to revise yet. Say 'prepare' first.")]
            self.generate_preparation_pack(user, m, note=text[7:])
            m = self.store.get_mission(user, m["id"])
            return [reply(self.format_prep(m), cards.prep_review(m))]
        if low == "confirm" and m.get("prep"):
            m["prep_confirmed"] = True
            self.store.save_mission(user, m)
            return [reply("Preparation confirmed. Say **practice** when you're ready to rehearse.")]
        if action == "practice" or low in ("practice", "start practice", "practice again", "repeat", "practise"):
            line = self.start_simulation(user, m)
            who = m["fields"].get("counterpart") or "the other person"
            return [reply(f"*Practice {len(m['attempts']) + 1} starts. I'm now playing {who} (an AI simulation). "
                          "No feedback until you say **end**.*", cards.end_practice()), reply(line)]
        if low == "evaluate" and m["attempts"] and not m["attempts"][-1].get("evaluation"):
            return self._evaluate_latest(user, m)

        if action == "schedule_form" or low == "schedule":
            return [reply("When is the conversation? Reply like `schedule 2026-12-19 10:00 Europe/London`, "
                          "or use the form.", cards.schedule_form())]
        if action == "schedule" or low.startswith("schedule "):
            if action == "schedule":
                d, t, tz = str(sel.get("date", "")), str(sel.get("time", "")), str(sel.get("timezone", ""))
            else:
                parts = text.split()
                if len(parts) < 4:
                    raise ScheduleError("Please write: schedule YYYY-MM-DD HH:MM Area/City")
                d, t, tz = parts[1], " ".join(parts[2:-1]), parts[-1]
            rems = self.generate_training_schedule(user, m, d, t, tz)
            if not rems:
                return [reply("There isn't enough time left for a practice reminder. Say **practice** now instead.")]
            return [reply("**Proposed practice schedule** (not active until you confirm):\n" + self.format_reminders(rems)
                          + "\n\nSay **confirm reminders** or **cancel reminders**.", cards.schedule_review(rems))]
        if action == "confirm_reminders" or low == "confirm reminders":
            n = self.store.set_reminder_status(user, None, "confirmed", mission_id=m["id"])
            return [reply(f"Confirmed {n} reminder(s). While this agent is running, Lango will try to message you at "
                          "those times. A reminder is marked delivered only when your chat acknowledges it; ASI:One "
                          "display of messages an agent sends on its own is not verified yet. Say `reminders` to check.")]
        if action == "cancel_reminders" or low == "cancel reminders":
            n = self.store.set_reminder_status(user, None, "cancelled", mission_id=m["id"])
            return [reply(f"Cancelled {n} reminder(s).")]
        if low.startswith("cancel reminder "):
            n = self.store.set_reminder_status(user, text.split()[2].upper(), "cancelled")
            return [reply("Reminder cancelled." if n else "I couldn't find that reminder.")]
        if low.startswith("move reminder "):
            parts = text.split()
            if len(parts) < 5:
                raise ScheduleError("Please write: move reminder R-XXXX YYYY-MM-DD HH:MM")
            rid = parts[2].upper()
            rem = next((r for r in self.store.reminders(user, m["id"]) if r["id"] == rid), None)
            if not rem:
                return [reply("I couldn't find that reminder.")]
            when = parse_event(parts[3], " ".join(parts[4:]), rem["timezone"])
            if when <= self.clock():
                raise ScheduleError("That time has already passed.")
            self.store.update_reminder_time(user, rid, when.astimezone(timezone.utc).isoformat(timespec="minutes"))
            return [reply(f"Moved {rid} to {when.strftime('%a %d %b, %H:%M')} ({rem['timezone']}).")]
        if low in ("reminders", "schedule status"):
            return [reply(self.format_reminders(self.store.reminders(user, m["id"])))]

        if action == "compare_speaker" or low.startswith("compare"):
            return self._compare(user, m, text, sel)

        # Anything else is more information about the mission.
        m, notes = self.update_mission_context(user, m, text)
        if m["status"] in ("prepared", "evaluated"):
            return [reply(" ".join(notes + ["Got it. Say **revise** to update your package with this, or **practice**."]))]
        return self._after_intake(m, notes)

    def _after_intake(self, m: dict, notes: list[str], first: bool = False) -> list[dict]:
        pre = (" ".join(notes) + "\n\n") if notes else ""
        if m.get("conflicts"):
            pre += "**Please check:** " + "; ".join(m["conflicts"]) + "\n\n"
        missing = self.missing(m)
        if missing:
            qs = " ".join(ASK[k] for k in missing[:2])
            intro = f"Mission `{m['id']}` created. " if first else ""
            return [reply(f"{pre}{intro}{qs}\n\n(You can also fill in the form, or paste an email or notes.)",
                          cards.intake_form(missing + [k for k in OPTIONAL if not m["fields"].get(k)]))]
        return [reply(f"{pre}I have what I need for mission `{m['id']}`. Say **prepare** to build your preparation, "
                      "or paste an email, previous messages or notes first so the simulation is closer to reality.",
                      cards.mission_review(m))]

    def _prepare(self, user: str, m: dict) -> list[dict]:
        if self.missing(m):
            return self._after_intake(m, ["A few details are still missing."])
        if m["status"] in ("simulating",):
            raise InvalidState("Finish the practice first (say 'end').")
        if m["status"] == "intake":
            m = self.store.save_mission(user, m, "ready")
        self.build_communication_persona(user, m)
        self.generate_preparation_pack(user, m)
        m = self.store.get_mission(user, m["id"])
        return [reply(self.format_prep(m), cards.prep_review(m))]

    def _finish_practice(self, user: str, m: dict) -> list[dict]:
        self.end_simulation(user, m)
        self.store.save_mission(user, m, "evaluated")
        return self._evaluate_latest(user, self.store.get_mission(user, m["id"]))

    def _evaluate_latest(self, user: str, m: dict) -> list[dict]:
        try:
            ev = self.evaluate_simulation(user, m, m["attempts"][-1])
        except LLMError as e:
            return [reply(f"Practice saved, but the evaluation failed: {e} Say **evaluate** to retry.")]
        plan = self.create_improvement_plan(user, self.store.get_mission(user, m["id"]))
        return [reply(self.format_evaluation(m, ev, plan), cards.after_evaluation())]

    def _compare(self, user: str, m: dict, text: str, sel: dict) -> list[dict]:
        body = text[len("compare"):].strip()
        only_me = re.fullmatch(r"me\s*=\s*(.+)", body, re.I)
        if m.get("pending_transcript") and (sel.get("me") or only_me):
            me = str(sel.get("me") or only_me.group(1)).strip()
            return [reply(self._format_real(self.compare_real_transcript(user, m, m["pending_transcript"], me)))]
        if low_me := re.match(r"^me\s*=\s*([^\n]+)\n", body, re.I):
            body = body[low_me.end():]
        if len(body) < 40:
            return [reply("Paste the real conversation after `compare`, one line per turn with a speaker label, e.g.\n"
                          "`compare`\n`Me: ...`\n`Client: ...`\nI only compare conversations you provide, with the "
                          "other participants' consent.")]
        labels = self.speaker_labels(body)
        if len(labels) < 2:
            return [reply("I need speaker labels on each line (for example `Me:` and `Client:`) so I only assess "
                          "your own words. I won't guess who said what.")]
        me = low_me.group(1).strip() if low_me else next((l for l in labels if l.lower() in ("me", "i", "user", "you")), None)
        if me:
            return [reply(self._format_real(self.compare_real_transcript(user, m, body, me)))]
        m["pending_transcript"] = body[:30000]
        self.store.save_mission(user, m)
        return [reply(f"I found these speakers: {', '.join(labels)}. Which one is you? Reply `compare me=<label>`, "
                      "or use the form.", cards.speaker_pick(labels))]

    @staticmethod
    def _format_real(r: dict) -> str:
        asked = bullets(r.get("practiced_vs_asked", []), lambda x: f"{x.get('question_actually_asked')} · "
                        f"{'practiced' if x.get('was_practiced') else 'not practiced'}" if isinstance(x, dict) else x)
        return (f"## Real conversation vs practice\nSpeakers: {r['speaker_mapping']}\n\n**Questions actually asked**\n{asked}\n\n"
                f"**Handled well**\n{bullets(r.get('handled_well', []))}\n\n**Struggled**\n{bullets(r.get('struggled', []))}\n\n"
                f"**Goal achieved:** {r.get('goal_achieved')} · {r.get('goal_evidence', '')}\n\n"
                f"**Next time**\n{bullets(r.get('next_time', []))}\n\n*Text-only comparison; only your lines were assessed.*")
