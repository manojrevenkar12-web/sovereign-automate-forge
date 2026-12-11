"""Check that a rerun of the study matches the committed results.

The study has no training step and every draw is keyed, so a rerun follows the same path on any machine; only
floating-point sums can differ in the last bits on another CPU. Counts, verdicts and paths must match exactly; real
numbers must match within the tolerance in configs/platform.yml (`reproduction`).
"""

from __future__ import annotations

from saf.study.claims import evaluate


def _leaves(d, prefix=""):
    if isinstance(d, dict):
        for k, v in d.items():
            yield from _leaves(v, f"{prefix}.{k}" if prefix else str(k))
    elif isinstance(d, list):
        for i, v in enumerate(d):
            yield from _leaves(v, f"{prefix}[{i}]")
    else:
        yield prefix, d


def check(committed: dict, rerun: dict, claims: list, tol: dict) -> dict:
    a = dict(_leaves({k: v for k, v in committed.items() if k != "seconds"}))
    b = dict(_leaves({k: v for k, v in rerun.items() if k != "seconds"}))
    problems, identical, worst = [], True, (0.0, "")
    if a.keys() != b.keys():
        problems.append(f"keys differ: {sorted(a.keys() ^ b.keys())[:5]}")
    for key in sorted(a.keys() & b.keys()):
        x, y = a[key], b[key]
        if x == y:
            continue
        identical = False
        if not all(isinstance(v, float) for v in (x, y)):
            problems.append(f"{key}: {x} != {y} (must match exactly)")
            continue
        gap = abs(x - y)
        rel = gap / max(abs(x), abs(y))
        if rel > worst[0]:
            worst = (rel, key)
        if gap > max(tol["abs"], tol["rel"] * max(abs(x), abs(y))):
            problems.append(f"{key}: {x} vs {y}")
    va = {e["id"]: e["holds"] for e in evaluate(committed, claims)}
    vb = {e["id"]: e["holds"] for e in evaluate(rerun, claims)}
    for cid in va:
        if va[cid] != vb.get(cid):
            problems.append(f"claim {cid}: {va[cid]} committed, {vb.get(cid)} on rerun")
    return {"identical": identical, "ok": not problems, "problems": problems, "worst_rel": round(worst[0], 6), "worst_key": worst[1]}
