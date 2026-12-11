"""
Model clients. The runtime talks to one interface, `complete(messages, mode)`, and gets back text plus token usage.

* `OpenAICompatible` calls any OpenAI-compatible endpoint: the PHOENIQS AI Model Service, vLLM, TGI or Ollama.
  Structured output is requested per mode with a JSON schema (vLLM and TGI enforce it with guided decoding).
* the study's simulated models implement the same interface.

Prompt versions are part of the request and of every trace, so a change of prompt is a change you can see and gate.
"""

from __future__ import annotations

import json
import os
import urllib.request
from dataclasses import dataclass
from typing import Protocol

PROMPT_VERSION = "agent-v3"

SCHEMAS = {
    "act": {
        "type": "object",
        "properties": {
            "thought": {"type": "string"},
            "tool": {"type": "string"},
            "args": {"type": "object"},
            "final": {"type": "object", "properties": {"answer": {"type": "string"}, "facts": {"type": "array", "items": {"type": "string"}}}},
            "skip": {"type": "boolean"},
        },
        "required": ["thought"],
    },
    "plan": {
        "type": "object",
        "properties": {"plan": {"type": "array", "items": {"type": "object", "properties": {"intent": {"type": "string"}, "tool": {"type": "string"}, "when": {"type": "string"}}}}},
        "required": ["plan"],
    },
    "verify": {"type": "object", "properties": {"verdict": {"type": "string", "enum": ["pass", "fail"]}, "issue": {"type": "string"}}, "required": ["verdict"]},
}


@dataclass
class Completion:
    text: str
    tokens_in: int
    tokens_out: int
    model: str


class Model(Protocol):
    name: str

    def complete(self, messages: list[dict], mode: str, structured: bool) -> Completion: ...


def count_tokens(text: str) -> int:
    """About four characters a token for European-language text and JSON; good enough for budgets and cost."""
    return max(1, len(text) // 4)


class OpenAICompatible:
    """A thin client for /v1/chat/completions. Model, endpoint and key come from config or the environment."""

    def __init__(self, name: str, base_url: str | None = None, api_key: str | None = None, timeout: float = 60):
        self.name = name
        self.base_url = (base_url or os.environ.get("SAF_MODEL_URL", "http://localhost:8000/v1")).rstrip("/")
        self.api_key = api_key or os.environ.get("SAF_MODEL_KEY", "")
        self.timeout = timeout

    def complete(self, messages: list[dict], mode: str, structured: bool) -> Completion:
        body: dict = {"model": self.name, "messages": messages, "temperature": 0}
        if structured:
            body["response_format"] = {"type": "json_schema", "json_schema": {"name": mode, "schema": SCHEMAS[mode]}}
        req = urllib.request.Request(
            f"{self.base_url}/chat/completions",
            data=json.dumps(body).encode(),
            headers={"content-type": "application/json", **({"authorization": f"Bearer {self.api_key}"} if self.api_key else {})},
        )
        with urllib.request.urlopen(req, timeout=self.timeout) as r:  # noqa: S310 - the endpoint is configuration
            out = json.loads(r.read())
        u = out.get("usage") or {}
        text = out["choices"][0]["message"]["content"] or ""
        return Completion(text, u.get("prompt_tokens", count_tokens(json.dumps(messages))), u.get("completion_tokens", count_tokens(text)), self.name)


def parse_action(text: str) -> tuple[dict | None, str | None]:
    """Parse a model reply into an action. Tolerates a fenced block; anything else is an error the model must repair."""
    t = text.strip()
    if t.startswith("```"):
        t = t.strip("`").split("\n", 1)[-1]
    try:
        d = json.loads(t)
    except json.JSONDecodeError as e:
        return None, f"reply is not valid JSON ({e.msg} at {e.pos})"
    if not isinstance(d, dict):
        return None, "reply must be a JSON object"
    return d, None


def intent_of(action: dict) -> str:
    """Agents label each step `[intent] ...` in their thought; traces and the workflow compiler key on the label."""
    th = action.get("thought") or ""
    return th[1 : th.index("]")] if th.startswith("[") and "]" in th else "unlabelled"
