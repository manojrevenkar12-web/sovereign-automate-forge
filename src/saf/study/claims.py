"""Evaluate pre-registered claims against a results file. A claim holds only if every one of its checks holds."""

from __future__ import annotations

import operator

OPS = {">=": operator.ge, ">": operator.gt, "<=": operator.le, "<": operator.lt, "==": operator.eq}


def get(d: dict, path: str):
    cur = d
    for part in path.split("."):
        cur = cur[int(part)] if isinstance(cur, list) else cur[part]
    return cur


def check(results: dict, c: dict) -> tuple[bool, float, float]:
    lhs = float(get(results, c["path"]))
    rhs = float(get(results, c["ref"])) if "ref" in c else float(c["value"])
    rhs = rhs * c.get("factor", 1.0) + c.get("add", 0.0)
    return bool(OPS[c["op"]](lhs, rhs)), lhs, rhs


def evaluate(results: dict, claims: list[dict]) -> list[dict]:
    out = []
    for cl in claims:
        checks = [check(results, c) for c in cl["checks"]]
        out.append(
            {
                "id": cl["id"],
                "text": cl["text"],
                "holds": all(ok for ok, _, _ in checks),
                "checks": [
                    {"path": c["path"], "op": c["op"], "lhs": round(lhs, 4), "rhs": round(rhs, 4), "ok": ok}
                    for c, (ok, lhs, rhs) in zip(cl["checks"], checks)
                ],
            }
        )
    return out
