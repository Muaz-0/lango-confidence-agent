"""ASI:One client (OpenAI-compatible chat completions). The only runtime LLM provider."""
from __future__ import annotations

import json
import os
import re
import time
from typing import Any, Protocol

import httpx

DEFAULT_BASE_URL = "https://api.asi1.ai/v1"
DEFAULT_MODEL = "asi1"  # as used in fetchai/innovation-lab-examples; override with ASI1_MODEL


class LLMError(Exception):
    """The model could not be reached or returned something unusable. Safe to show a short message."""


class LLM(Protocol):
    def complete(self, system: str, messages: list[dict[str, str]], *, json_mode: bool = False,
                 max_tokens: int = 1200, temperature: float = 0.4) -> str: ...


THINK = re.compile(r"<think>.*?</think>", re.S | re.I)


def strip_reasoning(text: str) -> str:
    """Some reasoning models prepend <think>...</think>; it must never reach the user or the JSON parser."""
    return THINK.sub("", text).strip()


def parse_json(text: str) -> dict[str, Any]:
    """Reads a JSON object from a model reply, tolerating code fences and text around it."""
    t = strip_reasoning(text)
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", t, flags=re.S)
    start, end = t.find("{"), t.rfind("}")
    if start < 0 or end <= start:
        raise LLMError("The model did not return JSON.")
    try:
        return json.loads(t[start : end + 1])
    except json.JSONDecodeError as e:
        raise LLMError(f"The model returned invalid JSON: {e.msg}") from e


class ASI1Client:
    def __init__(self, api_key: str | None = None, model: str | None = None, base_url: str | None = None,
                 timeout: float | None = None):
        # Read the environment here, not at import time, so values loaded from .env later still apply.
        self.api_key = (api_key if api_key is not None else os.getenv("ASI1_API_KEY", "")).strip()
        self.model = model or os.getenv("ASI1_MODEL") or DEFAULT_MODEL
        self.base_url = (base_url or os.getenv("ASI1_BASE_URL") or DEFAULT_BASE_URL).rstrip("/")
        self.timeout = timeout or float(os.getenv("ASI1_TIMEOUT", "90"))

    @property
    def configured(self) -> bool:
        return bool(self.api_key)

    def complete(self, system, messages, *, json_mode=False, max_tokens=1200, temperature=0.4) -> str:
        if not self.api_key:
            raise LLMError("ASI1_API_KEY is not set. See START_HERE.md, step 3.")
        sys_text = system + ("\n\nReply with one JSON object only, no other text." if json_mode else "")
        body = {
            "model": self.model,
            "messages": [{"role": "system", "content": sys_text}, *messages],
            "max_tokens": max_tokens,
            "temperature": temperature,
        }
        r = None
        for attempt in (1, 2):  # one retry, only for gateway errors
            try:
                r = httpx.post(
                    f"{self.base_url}/chat/completions",
                    json=body,
                    headers={"Authorization": f"Bearer {self.api_key}"},
                    timeout=httpx.Timeout(self.timeout, connect=10.0),
                )
            except httpx.TimeoutException as e:
                raise LLMError(f"ASI:One did not answer within {int(self.timeout)} seconds. Please try again.") from e
            except httpx.HTTPError as e:
                raise LLMError(f"Could not reach ASI:One ({type(e).__name__}).") from e
            if r.status_code not in (502, 503, 504) or attempt == 2:
                break
            time.sleep(2)
        if r.status_code == 401:
            raise LLMError("ASI:One rejected the API key (401). Check ASI1_API_KEY.")
        if r.status_code == 429:
            raise LLMError("ASI:One rate limit reached (429). Please try again in a minute.")
        if r.status_code in (400, 404) and "model" in r.text.lower():
            raise LLMError(f"ASI:One does not accept the model '{self.model}'. Set ASI1_MODEL in .env "
                           "(see START_HERE.md).")
        if r.status_code >= 400:
            raise LLMError(f"ASI:One returned HTTP {r.status_code}.")
        try:
            choice = r.json()["choices"][0]
            content = choice["message"]["content"]
        except (KeyError, IndexError, ValueError, TypeError) as e:
            raise LLMError("ASI:One returned an unexpected response.") from e
        if not isinstance(content, str) or not strip_reasoning(content):
            raise LLMError("ASI:One returned an empty reply.")
        if choice.get("finish_reason") == "length" and json_mode:
            raise LLMError("The AI reply was cut off before it finished. Please try again.")
        return strip_reasoning(content)
