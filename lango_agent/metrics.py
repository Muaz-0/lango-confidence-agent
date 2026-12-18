"""Deterministic, text-only communication metrics. Same method for every attempt, so attempts compare fairly.
These are measurements of the typed transcript only: no audio, no confidence or emotion is inferred."""
from __future__ import annotations

import re
from collections import Counter

FILLERS = ["um", "uh", "erm", "you know", "basically", "actually", "kind of", "sort of", "like i said"]
HEDGES = ["maybe", "i think", "probably", "i guess", "hopefully", "i'm not sure", "i am not sure", "perhaps",
          "might", "kind of", "sort of", "just"]
APOLOGIES = ["sorry", "apologize", "apologise", "apologies"]
WORD = re.compile(r"[A-Za-z\u00C0-\u024F']+|\d+")
SPECIFIC = re.compile(
    r"\b(\d{1,2}(:\d{2})?\s?(am|pm)|\d+%|\d+\s?(days?|weeks?|hours?)|monday|tuesday|wednesday|thursday|friday|"
    r"saturday|sunday|january|february|march|april|may|june|july|august|september|october|november|december|"
    r"\d{4}-\d{2}-\d{2}|\d+)\b",
    re.I,
)

# Shown to the user so the numbers are transparent.
METRIC_LABELS = {
    "answers": "Answers given",
    "avg_words": "Average words per answer",
    "long_answers": "Answers over 120 words",
    "short_answers": "Answers under 6 words",
    "questions_asked": "Questions you asked",
    "specifics": "Concrete details (dates, numbers, times)",
    "hedges_per_100": "Hedging words per 100 words",
    "fillers_per_100": "Typed filler words per 100 words",
    "apologies": "Apologies",
    "repetition": "Repeated 3-word phrases (%)",
}


def _count_phrases(text: str, phrases: list[str]) -> int:
    t = " " + re.sub(r"[^a-z' ]+", " ", text.lower()) + " "
    return sum(t.count(f" {p} ") for p in phrases)


def text_metrics(user_turns: list[str]) -> dict[str, float]:
    turns = [t.strip() for t in user_turns if t and t.strip()]
    words_per = [len(WORD.findall(t)) for t in turns]
    total = sum(words_per) or 1
    joined = " ".join(turns)
    tokens = [w.lower() for w in WORD.findall(joined)]
    grams = Counter(tuple(tokens[i : i + 3]) for i in range(max(0, len(tokens) - 2)))
    repeated = sum(c - 1 for c in grams.values() if c > 1)
    return {
        "answers": len(turns),
        "avg_words": round(sum(words_per) / len(turns), 1) if turns else 0.0,
        "long_answers": sum(1 for n in words_per if n > 120),
        "short_answers": sum(1 for n in words_per if n < 6),
        "questions_asked": sum(t.count("?") for t in turns),
        "specifics": len(SPECIFIC.findall(joined)),
        "hedges_per_100": round(_count_phrases(joined, HEDGES) * 100 / total, 1),
        "fillers_per_100": round(_count_phrases(joined, FILLERS) * 100 / total, 1),
        "apologies": _count_phrases(joined, APOLOGIES),
        "repetition": round(repeated * 100 / max(1, len(grams)), 1),
    }


# Rubric: each criterion is scored 1-5 by the coach with a quoted piece of evidence.
RUBRIC = {
    "clarity": "Ideas are easy to follow",
    "structure": "Answers have a clear point, reason and next step",
    "relevance": "Answers address what was asked",
    "position": "Explains and justifies own position",
    "objections": "Handles pushback without giving in or getting defensive",
    "professionalism": "Respectful, calm, trustworthy tone",
    "outcome": "Moves the conversation toward the stated goal",
    "grammar": "Grammatically correct",
    "vocabulary": "Precise, varied word choice",
    "natural_phrasing": "Sounds natural for the situation",
}
COMMUNICATION = ["clarity", "structure", "relevance", "position", "objections", "professionalism", "outcome"]
LANGUAGE = ["grammar", "vocabulary", "natural_phrasing"]


def clean_rubric(raw: dict) -> dict[str, dict]:
    """Keeps only known criteria with integer scores 1-5; anything malformed is dropped, not guessed."""
    out = {}
    for key in RUBRIC:
        item = raw.get(key) if isinstance(raw, dict) else None
        if not isinstance(item, dict):
            continue
        try:
            score = int(round(float(item.get("score"))))
        except (TypeError, ValueError):
            continue
        if 1 <= score <= 5:
            out[key] = {"score": score, "evidence": str(item.get("evidence", ""))[:300]}
    return out


def rubric_summary(rubric: dict[str, dict]) -> dict[str, float | None]:
    def avg(keys):
        vals = [rubric[k]["score"] for k in keys if k in rubric]
        return round(sum(vals) / len(vals), 2) if vals else None
    return {"communication": avg(COMMUNICATION), "language": avg(LANGUAGE), "overall": avg(list(RUBRIC))}


def compare(first: dict, second: dict) -> list[dict]:
    """Side by side rows for two attempts, using the same rubric and metrics for both."""
    rows = []
    for key, label in RUBRIC.items():
        a, b = first["rubric"].get(key, {}).get("score"), second["rubric"].get(key, {}).get("score")
        if a is not None and b is not None:
            rows.append({"metric": label, "first": a, "second": b, "change": b - a, "kind": "rubric (1-5)"})
    for key, label in METRIC_LABELS.items():
        a, b = first["metrics"].get(key), second["metrics"].get(key)
        if a is not None and b is not None:
            rows.append({"metric": label, "first": a, "second": b, "change": round(b - a, 1), "kind": "count"})
    return rows
