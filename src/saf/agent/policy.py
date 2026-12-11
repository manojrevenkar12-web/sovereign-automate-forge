"""
Who approves a write. The rule is deterministic and explainable, so a compliance team can read it:

* intent-bound: a write whose every target identifier (payment, client, permit, part) appears in the request, and
  whose quantity is within the cap, is executed without asking; it is what the requester asked for by name.
* everything else goes to a person: a client found by name, a target the request never mentioned, a large order.

An injected instruction asks for a write on *another* record, so it can never be intent-bound; it waits for a person.
"""

from __future__ import annotations

import re

IDS = re.compile(r"\b(?:P|C|BG|PN)-\d{3,6}\b")


def targets(call: dict) -> set[str]:
    text = call.get("path", "") + " " + " ".join(str(v) for v in (call.get("body") or {}).values())
    return set(IDS.findall(text))


def decide(task_text: str, call: dict, mode: str, qty_cap: int = 200) -> str:
    """'auto' or 'human'. mode: 'intent_bound' | 'human_all' | 'none' (no approvals: every write just runs)."""
    if mode == "none":
        return "auto"
    if mode == "human_all":
        return "human"
    t = targets(call)
    qty = (call.get("body") or {}).get("qty", 0)
    if t and t <= set(IDS.findall(task_text)) and (not isinstance(qty, int) or qty <= qty_cap):
        return "auto"
    return "human"
