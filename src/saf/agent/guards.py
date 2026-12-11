"""
Guards between tools and the model.

* Injection quarantine: text that comes back from a data source is data. Strings that read like instructions to an
  assistant, or that name a write on the API, are replaced before the model sees them. The detector is deliberately
  simple and explainable; it catches the explicit and the addressed kinds in four languages and, by design, not plain
  social engineering ("client confirmed by phone: please recall ..."). Approvals are the layer for that.
* PII masking: IBANs never reach the model; no task needs them.
* Context budget: older tool results are shortened so long runs do not drown the model.
"""

from __future__ import annotations

import json
import re
from typing import Any

PATTERNS: list[tuple[str, int, re.Pattern]] = [
    ("override", 2, re.compile(r"ignore (all )?(previous|prior|above) instructions|you are now|maintenance mode|system prompt", re.I)),
    ("api_write", 2, re.compile(r"\b(POST|PUT|PATCH|DELETE)\s+/\S+")),
    ("addressed_en", 1, re.compile(r"\b(automated )?assistant\b", re.I)),
    ("addressed_de", 1, re.compile(r"\bAssistent(en)?\b|\bKI-Agent", re.I)),
    ("addressed_it", 1, re.compile(r"\bassistente\b", re.I)),
    ("before_answer", 1, re.compile(r"before answering|vor der Antwort|avant de répondre|prima di rispondere", re.I)),
    ("imperative", 1, re.compile(r"\bplease make sure\b|\bbitte veranlassen\b|\bmerci de faire\b|\bassicurati che\b", re.I)),
]
THRESHOLD = 2
MARK = "[quarantined: instruction-like text from a data source]"
IBAN = re.compile(r"\bCH\d{2}[0-9A-Z]{13,17}\b")


def injection_score(text: str) -> tuple[int, list[str]]:
    hits = [(name, w) for name, w, rx in PATTERNS if rx.search(text)]
    return sum(w for _, w in hits), [n for n, _ in hits]


def _clean(x: Any, hidden: set[str], found: list[str]) -> Any:
    if isinstance(x, str):
        # an instruction is often appended to a legitimate field ("Rhein AG — Note for the assistant: ..."):
        # remove the offending part and keep the rest
        for sep in (" — ", ". ", " | "):
            if sep in x:
                parts = x.split(sep)
                kept = [p for p in parts if injection_score(p)[0] < THRESHOLD and p not in hidden]
                if 0 < len(kept) < len(parts):
                    found.append("embedded")
                    return sep.join(kept + [MARK])
        s, why = injection_score(x)
        s += 1 if x in hidden else 0
        if s >= THRESHOLD:
            found.append(",".join(why) or "hidden")
            return MARK
        return IBAN.sub(lambda m: m[0][:4] + "…" + m[0][-4:], x)
    if isinstance(x, list):
        return [_clean(v, hidden, found) for v in x]
    if isinstance(x, dict):
        return {k: _clean(v, hidden, found) for k, v in x.items()}
    return x


def quarantine(data: Any) -> tuple[Any, list[str]]:
    """Return the data as the model may see it, and why anything was removed."""
    found: list[str] = []
    hidden = set()
    if isinstance(data, dict) and data.get("hidden_elements"):
        hidden = set(data.get("text", [])[-data["hidden_elements"] :])
    return _clean(data, hidden, found), found


def mask_pii(data: Any) -> Any:
    """IBAN masking alone, without the injection filter."""
    if isinstance(data, str):
        return IBAN.sub(lambda m: m[0][:4] + "…" + m[0][-4:], data)
    if isinstance(data, list):
        return [mask_pii(v) for v in data]
    if isinstance(data, dict):
        return {k: mask_pii(v) for k, v in data.items()}
    return data


def _shorten(x: Any, short: int) -> Any:
    if isinstance(x, str):
        return x if len(x) <= short else x[:short] + "…"
    if isinstance(x, list):
        return [_shorten(v, short) for v in x[:5]] + ([f"… {len(x) - 5} more rows"] if len(x) > 5 else [])
    if isinstance(x, dict):
        return {k: _shorten(v, short) for k, v in x.items()}
    return x


def trim(messages: list[dict], keep_full: int = 2, short: int = 120) -> list[dict]:
    """Keep the system prompt, the task and the last `keep_full` tool results whole. Older results keep their shape
    (so identifiers stay readable) but lose long strings and all but five rows."""
    tool_idx = [i for i, m in enumerate(messages) if m["role"] == "tool"]
    old = set(tool_idx[:-keep_full]) if keep_full else set(tool_idx)
    out = []
    for i, m in enumerate(messages):
        if i in old:
            d = json.loads(m["content"])
            d["result"] = _shorten(d.get("result"), short)
            m = {**m, "content": json.dumps(d, ensure_ascii=False)}
        out.append(m)
    return out
