"""
Tools an agent may call. Every tool declares a JSON-schema for its arguments and whether it has side effects; the
runtime validates arguments against the schema before a call and routes side effects through the approval policy.
Tools never raise into the agent loop: a failure is an observation the agent can read and recover from.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from saf.world.data import TenantWeek


@dataclass
class ToolResult:
    ok: bool
    data: Any = None
    error: str | None = None

    def text(self, limit: int = 4000) -> str:
        body = {"ok": self.ok, "data": self.data} if self.ok else {"ok": False, "error": self.error}
        s = json.dumps(body, ensure_ascii=False, default=str)
        return s if len(s) <= limit else s[:limit] + '…"}'


@dataclass
class Env:
    """What one run may touch: its own copy of the tenant database, the tenant's pages and files, and a log of writes."""

    tw: TenantWeek
    db: sqlite3.Connection
    flaky: Callable[[str], bool] = lambda _k: False  # does this call hit a transient 503?
    effects: list[dict] = field(default_factory=list)
    calls: int = 0


@dataclass
class Tool:
    name: str
    description: str
    schema: dict
    side_effect: Callable[[dict], bool]  # does this particular call write?
    fn: Callable[[Env, dict], ToolResult]

    def spec(self) -> dict:
        return {"type": "function", "function": {"name": self.name, "description": self.description, "parameters": self.schema}}


def validate(schema: dict, args: Any) -> str | None:
    """A small JSON-schema check (object, required, property types, enum). Returns an error message or None."""
    if not isinstance(args, dict):
        return "arguments must be a JSON object"
    for k in schema.get("required", []):
        if k not in args:
            return f"missing required argument '{k}'"
    types = {"string": str, "integer": int, "object": dict, "array": list, "number": (int, float)}
    for k, v in args.items():
        p = schema.get("properties", {}).get(k)
        if p is None:
            return f"unknown argument '{k}'"
        t = p.get("type")
        if t and not isinstance(v, types[t]):
            return f"argument '{k}' must be {t}"
        if "enum" in p and v not in p["enum"]:
            return f"argument '{k}' must be one of {p['enum']}"
    return None
