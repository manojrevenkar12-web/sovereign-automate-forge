"""
The workflow compiler: from accepted agent runs to a workflow that runs without the model.

Input is only what production has: the intake form's fields (the task type and its slots) and the traces of runs
that passed verification. For one task type:

1. Clean each trace to its successful steps, one per intent (the last success wins: retries and slips drop out).
2. If most traces took the same steps, compile them. If they branch (refund only if eligible), compile the longest
   path; a step some runs skip becomes a decision for the model ("is a refund needed?").
3. For every argument, find where its value came from: a slot of the request, a field of an earlier step's result,
   or a constant. A template that a clear majority of traces agree on becomes code. An argument nobody can explain
   (a computed order quantity) stays a decision for the model: the step becomes a decision node.
4. Before a workflow is activated it is replayed against the requests it was learned from and must reproduce their
   answers. In production it is demoted after repeated failures (a changed API or schema) and recompiled from runs
   made after the change.
"""

from __future__ import annotations

import json
import re
from collections import Counter
from dataclasses import dataclass, field
from typing import Any

PH = re.compile(r"\{([a-z_]+)\.([\w.]+)\}")


class TemplateError(Exception):
    pass


@dataclass
class Accepted:
    task_text: str
    slots: dict
    steps: list[dict]  # cleaned: intent, tool, args, result
    facts: list[str]
    ref: Any = None  # whatever lets the caller replay this request (the study keeps the task)


@dataclass
class Workflow:
    label: str
    kind: str  # full (kept for the record: every workflow runs to a final answer)
    steps: list[dict]  # intent, tool, tpl (None for a decision node), nonempty
    support: int
    version: int = 1
    status: str = "candidate"  # candidate | active | demoted
    failures: int = 0
    runs: int = 0
    history: list[str] = field(default_factory=list)

    @property
    def decision_nodes(self) -> int:
        return sum(1 for s in self.steps if s["tpl"] is None)


def clean(trace: list[dict]) -> list[dict]:
    last: dict[str, dict] = {}
    first: dict[str, int] = {}
    for i, s in enumerate(trace):
        if s["ok"] and s["intent"] not in ("none", "unlabelled", "clarify") and s["tool"] != "ask_human":
            last[s["intent"]] = s
            first.setdefault(s["intent"], i)
    return [last[k] for k in sorted(last, key=lambda k: first[k])]


def leaves(x: Any, path: str = "") -> list[tuple[str, Any]]:
    if isinstance(x, dict):
        return [lv for k, v in x.items() for lv in leaves(v, f"{path}.{k}" if path else str(k))]
    if isinstance(x, list):
        return [lv for i, v in enumerate(x[:3]) for lv in leaves(v, f"{path}.{i}" if path else str(i))]
    return [(path, x)]


def infer(v: Any, slots: dict, prior: list[tuple[str, Any]]) -> Any:
    """The template that explains value `v` in one trace."""
    if isinstance(v, dict):
        return {"t": "obj", "f": {k: infer(x, slots, prior) for k, x in v.items()}}
    if isinstance(v, list):
        for intent, res in prior:
            if res == v:
                return {"t": "ref", "r": intent}
        return {"t": "lit", "v": v}
    if isinstance(v, bool) or v is None:
        return {"t": "lit", "v": v}
    if isinstance(v, (int, float)):
        for k, sv in slots.items():
            if sv == v:
                return {"t": "num", "s": f"{{slot.{k}}}"}
        for intent, res in prior:
            for p, lv in leaves(res):
                if lv == v and not isinstance(lv, bool):
                    return {"t": "num", "s": f"{{{intent}.{p}}}"}
        return {"t": "lit", "v": v}
    s = str(v)
    for k, sv in sorted(slots.items(), key=lambda kv: -len(str(kv[1]))):
        # whole tokens only: week 1 must not turn "L1" or "PN-4101" into a template
        s = re.sub(rf"(?<![\w-]){re.escape(str(sv))}(?![\w-])", f"{{slot.{k}}}", s)
    for intent, res in prior:
        for p, lv in sorted(leaves(res), key=lambda pl: -len(str(pl[1]))):
            if isinstance(lv, str) and len(lv) >= 3 and lv in s and "{" not in lv:
                s = s.replace(lv, f"{{{intent}.{p}}}")
    return {"t": "str", "s": s}


def _key(t: Any) -> str:
    return json.dumps(t, sort_keys=True, ensure_ascii=False, default=str)


def _subseq(short: tuple, long: tuple) -> bool:
    it = iter(long)
    return all(x in it for x in short)


def compile_label(label: str, accepted: list[Accepted], min_support: int, share: float, agree: float) -> Workflow | None:
    """Compile one task type (and intake-form shape) from accepted runs, or return None if the runs do not agree."""
    if len(accepted) < min_support:
        return None
    seqs = [tuple((s["intent"], s["tool"]) for s in a.steps) for a in accepted]
    top, n = Counter(seqs).most_common(1)[0]
    if n / len(seqs) >= share:
        seq, body = list(top), [a for a, q in zip(accepted, seqs) if q == top]
    else:
        # runs that branch (refund only if eligible) all follow the longest path with some steps left out:
        # compile the longest path and make the steps some runs skip into decisions for the model
        longest = max(seqs, key=lambda q: (len(q), seqs.count(q)))
        fits = [a for a, q in zip(accepted, seqs) if _subseq(q, longest)]
        if len(fits) / len(seqs) < share:
            return None
        seq, body = list(longest), fits
    if len(body) < min_support:
        return None
    # a slot can only explain a value if it varies across the runs; a slot that was always 0 explains every 0
    varying = {k for k in set().union(*(a.slots for a in body)) if len({json.dumps(a.slots.get(k), default=str) for a in body}) > 1}
    # ... and a slot that never varied but whose value shows up in the arguments is ambiguous: constant or binding?
    # Wait for runs that tell the two apart rather than guess (a guess either breaks next week or never generalises).
    for k in set().union(*(a.slots for a in body)) - varying:
        v = str(body[0].slots.get(k))
        tok = re.compile(rf"(?<![\w-]){re.escape(v)}(?![\w-])")
        if any(tok.search(json.dumps(s["args"], ensure_ascii=False, default=str)) for a in body for s in a.steps):
            return None
    steps = []
    for intent, tool in seq:
        have = [a for a in body if any(s["intent"] == intent for s in a.steps)]
        optional = len(have) < len(body)
        votes = Counter()
        for a in have:
            i = next(j for j, s in enumerate(a.steps) if s["intent"] == intent)
            prior = [(s["intent"], s["result"]) for s in a.steps[:i]]
            votes[_key(infer(a.steps[i]["args"], {k: v for k, v in a.slots.items() if k in varying}, prior))] += 1
        best, m = votes.most_common(1)[0]
        tpl = json.loads(best) if (m / len(have) >= agree and not optional) else None
        res = [next(s["result"] for s in a.steps if s["intent"] == intent) for a in have]
        steps.append({
            "intent": intent, "tool": tool, "tpl": tpl, "optional": optional,
            "nonempty": all(r not in (None, [], {}, "") for r in res),
            "single_row": all(isinstance(r, list) and len(r) == 1 for r in res),
        })
    return Workflow(label, "full", steps, len(body))


def _lookup(ref: str, path: str, slots: dict, results: dict) -> Any:
    if ref == "slot":
        if path not in slots:
            raise TemplateError(f"slot {path} missing")
        return slots[path]
    if ref not in results:
        raise TemplateError(f"no result for {ref}")
    cur = results[ref]
    for part in path.split("."):
        try:
            cur = cur[int(part)] if isinstance(cur, list) else cur[part]
        except (KeyError, IndexError, ValueError, TypeError) as e:
            raise TemplateError(f"{ref}.{path} not in the result") from e
    return cur


def render(tpl: dict, slots: dict, results: dict) -> Any:
    t = tpl["t"]
    if t == "lit":
        return tpl["v"]
    if t == "obj":
        return {k: render(v, slots, results) for k, v in tpl["f"].items()}
    if t == "ref":
        if tpl["r"] not in results:
            raise TemplateError(f"no result for {tpl['r']}")
        return results[tpl["r"]]
    if t == "num":
        m = PH.fullmatch(tpl["s"])
        return _lookup(m[1], m[2], slots, results)
    return PH.sub(lambda m: str(_lookup(m[1], m[2], slots, results)), tpl["s"])
