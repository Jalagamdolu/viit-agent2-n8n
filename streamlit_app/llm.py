"""One door for every AI call: Gemini Flash-Lite first, Groq as the fallback (as in the n8n agent).

Both are called through their OpenAI-compatible chat endpoints with plain httpx, so the app needs
no SDK. Every call takes one unit of the AI budget first and is logged (model, prompt name and
version, tokens, valid or not; never the text)."""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import httpx

ROOT = Path(__file__).resolve().parents[1]  # the repository
PROMPTS = ROOT / "prompts"
IST = timezone(timedelta(hours=5, minutes=30))

GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"
GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
GEMINI_MODEL = "gemini-3.5-flash-lite"
GROQ_MODEL = "openai/gpt-oss-120b"


class LimitReached(Exception):
    """The session or daily AI budget is used up (message is shown to the visitor)."""


class LlmUnavailable(Exception):
    """No provider answered."""


@dataclass
class Provider:
    name: str
    url: str
    key: str
    model: str


def providers(gemini_key: str, groq_key: str) -> list[Provider]:
    out = []
    if gemini_key:
        out.append(Provider("gemini", GEMINI_URL, gemini_key, GEMINI_MODEL))
    if groq_key:
        out.append(Provider("groq", GROQ_URL, groq_key, GROQ_MODEL))
    return out


def prompt(name: str, version: int, **values: str) -> str:
    text = (PROMPTS / name / f"v{version}.md").read_text(encoding="utf-8")
    for k, v in values.items():
        text = text.replace("{" + k + "}", v)
    return text


class Llm:
    def __init__(
        self,
        provs: list[Provider],
        take: Callable[[], str | None],
        log: Callable[[dict[str, Any]], None],
        post: Callable[..., httpx.Response] = httpx.post,
    ) -> None:
        self.provs, self.take, self.log, self.post = provs, take, log, post

    def chat(
        self,
        messages: list[dict[str, Any]],
        *,
        prompt_name: str,
        version: int,
        tools: list[dict[str, Any]] | None = None,
        json_mode: bool = False,
    ) -> dict[str, Any]:
        if not self.provs:
            raise LlmUnavailable("no AI key configured")
        refused = self.take()
        if refused:
            raise LimitReached(refused)
        body: dict[str, Any] = {"messages": messages, "temperature": 0.2}
        if tools:
            body["tools"], body["tool_choice"] = tools, "auto"
        if json_mode:
            body["response_format"] = {"type": "json_object"}
        for p in self.provs:
            for attempt in range(2):
                status, ok = "", False
                try:
                    r = self.post(p.url, headers={"Authorization": f"Bearer {p.key}"},
                                  json={**body, "model": p.model}, timeout=45.0)
                    status = str(r.status_code)
                    if r.status_code == 200:
                        data = r.json()
                        msg = data["choices"][0]["message"]
                        ok = True
                except (httpx.HTTPError, KeyError, IndexError, ValueError) as e:
                    status = type(e).__name__
                usage = (data.get("usage") or {}) if ok else {}
                self.log({"time": datetime.now(IST).strftime("%H:%M:%S IST"), "provider": p.name,
                          "model": p.model, "prompt": prompt_name, "version": version,
                          "tokens_in": usage.get("prompt_tokens", ""),
                          "tokens_out": usage.get("completion_tokens", ""),
                          "valid": ok, "status": status})
                if ok:
                    return {"message": msg, "provider": p.name, "model": p.model}
                if status not in ("429", "500", "502", "503", "504", "ReadTimeout", "ConnectError"):
                    break  # not worth a retry on this provider
                time.sleep(1.5 * (attempt + 1))
        raise LlmUnavailable("both AI models are unavailable")

    def json(self, text: str, *, prompt_name: str, version: int) -> dict[str, Any] | None:
        """A JSON-only call; None if the reply is not a JSON object."""
        out = self.chat([{"role": "user", "content": text}], prompt_name=prompt_name,
                        version=version, json_mode=True)
        raw = (out["message"].get("content") or "").strip()
        if raw.startswith("```"):
            raw = raw.strip("`").removeprefix("json").strip()
        try:
            data = json.loads(raw)
        except ValueError:
            return None
        return data if isinstance(data, dict) else None
