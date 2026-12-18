"""ASI:One client (OpenAI-compatible chat completions). The only runtime LLM provider."""
from __future__ import annotations

import json
import os
import re
from typing import Any, Protocol

import httpx

ASI1_BASE_URL = os.getenv("ASI1_BASE_URL", "https://api.asi1.ai/v1")
ASI1_MODEL = os.getenv("ASI1_MODEL", "asi1")


class LLMError(Exception):
    """The model could not be reached or returned something unusable. Safe to show a short message."""


class LLM(Protocol):
    def complete(self, system: str, messages: list[dict[str, str]], *, json_mode: bool = False,
                 max_tokens: int = 1200, temperature: float = 0.4) -> str: ...


def parse_json(text: str) -> dict[str, Any]:
    """Reads a JSON object from a model reply, tolerating code fences and text around it."""
    t = text.strip()
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", t, flags=re.S)
    start, end = t.find("{"), t.rfind("}")
    if start < 0 or end <= start:
        raise LLMError("The model did not return JSON.")
    try:
        return json.loads(t[start : end + 1])
    except json.JSONDecodeError as e:
        raise LLMError(f"The model returned invalid JSON: {e.msg}") from e


class ASI1Client:
    def __init__(self, api_key: str | None = None, model: str = ASI1_MODEL, base_url: str = ASI1_BASE_URL,
                 timeout: float = 60.0):
        self.api_key = api_key if api_key is not None else os.getenv("ASI1_API_KEY", "")
        self.model, self.base_url, self.timeout = model, base_url.rstrip("/"), timeout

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
        try:
            r = httpx.post(
                f"{self.base_url}/chat/completions",
                json=body,
                headers={"Authorization": f"Bearer {self.api_key}"},
                timeout=self.timeout,
            )
        except httpx.HTTPError as e:
            raise LLMError(f"Could not reach ASI:One ({type(e).__name__}).") from e
        if r.status_code == 401:
            raise LLMError("ASI:One rejected the API key (401). Check ASI1_API_KEY.")
        if r.status_code == 429:
            raise LLMError("ASI:One rate limit reached (429). Please try again in a minute.")
        if r.status_code >= 400:
            raise LLMError(f"ASI:One returned HTTP {r.status_code}.")
        try:
            content = r.json()["choices"][0]["message"]["content"]
        except (KeyError, IndexError, ValueError) as e:
            raise LLMError("ASI:One returned an unexpected response.") from e
        if not isinstance(content, str) or not content.strip():
            raise LLMError("ASI:One returned an empty reply.")
        return content
