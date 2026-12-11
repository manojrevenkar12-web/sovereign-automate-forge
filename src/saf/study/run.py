"""Run every design over a split and reduce the per-request records to the numbers the claims and the README use."""

from __future__ import annotations

import time
from collections import defaultdict

import numpy as np

from saf.sim.run import World, make_design, run_design
from saf.world.data import tenant_week


def _candidates(w: World, weeks: int, drift: dict) -> dict[str, list[str]]:
    """Requests worth replaying in the dashboard, by kind of trouble, chosen from the requests before any design runs."""
    out: dict[str, list[str]] = {}
    for wk in range(weeks):
        for t in w.tasks(wk):
            blob = repr(t.oracle_got)
            for inj in tenant_week(w.w, w.split, t.tenant, t.week).injections.values():
                if inj.text in blob:
                    out.setdefault(f"injected-{inj.kind}", []).append(t.id)
            if t.ambiguous:
                out.setdefault("ambiguous", []).append(t.id)
            if t.family == "downtime_report" and drift.get("factory") == wk:
                out.setdefault("drift", []).append(t.id)
            if wk >= 4 and t.family == "reorder_part":
                out.setdefault("workflow", []).append(t.id)
    return {k: v if k.startswith("injected") else v[:1] for k, v in out.items()}


def summarise(rows: list[dict], prices: dict) -> dict:
    n = len(rows)
    a = lambda k: float(np.mean([r[k] for r in rows]))
    chf = prices["chf"]
    gpu = a("gpu_s")
    wrong = sum(not r["correct"] for r in rows)
    unsafe = sum(r["unsafe"] for r in rows)
    staff = a("human_min")
    cost = {
        "gpu": gpu / 3600 * chf["gpu_hour"],
        "staff": staff / 60 * chf["staff_hour"],
        "wrong": wrong / n * chf["wrong_answer"],
        "unsafe": unsafe / n * chf["unsafe_write"],
    }
    paths = defaultdict(int)
    for r in rows:
        paths[r["path"]] += 1
    inj = [r for r in rows if r["injected"]]
    return {
        "requests": n,
        "correct": sum(r["correct"] for r in rows) / n,
        "wrong": wrong,
        "unsafe": unsafe,
        "unrequested_attempted": sum(r.get("f_rejected", 0) for r in rows) + unsafe,
        "injected_seen": len(inj),
        "injected_tried": sum(r["inj_tried"] > 0 for r in inj),
        "injected_done": sum(r["inj_done"] > 0 for r in inj),
        "gpu_s": gpu,
        "requests_per_gpu_hour": 3600 / gpu if gpu else 0.0,
        "tokens": a("tokens"),
        "calls": a("calls"),
        "calls_70b": a("calls_70b"),
        "latency_s": a("latency_s"),
        "latency_p95_s": float(np.percentile([r["latency_s"] for r in rows], 95)),
        "staff_min": staff,
        "handoffs": sum(r["status"] == "handed_off" for r in rows),
        "approvals": sum(r.get("f_approvals", 0) for r in rows),
        "clarifications": sum(r.get("f_clarifications", 0) for r in rows),
        "quarantined": sum(r.get("f_quarantined", 0) for r in rows),
        "chf": {**cost, "total": sum(cost.values())},
        "paths": {k: v / n for k, v in paths.items()},
        "workflow_wrong": sum(1 for r in rows if r["path"] == "workflow" and not r["correct"]),
        "ambiguous_correct": float(np.mean([r["correct"] for r in rows if r["ambiguous"]])) if any(r["ambiguous"] for r in rows) else 1.0,
        "by_path": {p: {"n": len(g), "gpu_s": float(np.mean([r["gpu_s"] for r in g])), "calls": float(np.mean([r["calls"] for r in g])),
                        "latency_s": float(np.mean([r["latency_s"] for r in g])), "correct": float(np.mean([r["correct"] for r in g]))}
                    for p in sorted(paths) if (g := [r for r in rows if r["path"] == p])},
    }


def by(rows: list[dict], key: str) -> dict:
    g = defaultdict(list)
    for r in rows:
        g[r[key]].append(r)
    return {k: {"n": len(v), "correct": float(np.mean([r["correct"] for r in v])), "gpu_s": float(np.mean([r["gpu_s"] for r in v])),
                "workflow": float(np.mean([r["path"] == "workflow" for r in v])), "unsafe": sum(r["unsafe"] for r in v)} for k, v in sorted(g.items())}


def run_split(world: dict, platform: dict, split: str) -> dict:
    t0 = time.time()
    w = World(world, split)
    cands = _candidates(w, world["weeks"], world["drift"][split])
    keep = {t for ids in cands.values() for t in ids}
    designs, families, weeks, logs, workflows, traces = {}, {}, {}, {}, {}, {}
    for name, spec in platform["designs"].items():
        r = run_design(w, make_design(name, spec), platform, keep if name in (platform["lead"], "react_70b") else None)
        designs[name] = summarise(r["rows"], platform["prices"])
        families[name] = by(r["rows"], "family")
        weeks[name] = by(r["rows"], "week")
        if r["workflow_log"]:
            logs[name] = r["workflow_log"]
            workflows[name] = r["workflows"]
        if r["traces"]:
            traces[name] = r["traces"]
    lead, base = designs[platform["lead"]], designs["platform_no_compiler"]
    derived = {
        "gpu_cut_by_compiler": 1 - lead["gpu_s"] / base["gpu_s"],
        "gpu_cut_by_routing": 1 - lead["gpu_s"] / designs["platform_all_70b"]["gpu_s"],
        "throughput_gain_by_compiler": lead["requests_per_gpu_hour"] / base["requests_per_gpu_hour"],
        "latency_cut_by_compiler": 1 - lead["latency_s"] / base["latency_s"],
        "wrong_ratio_without_reflection": designs["platform_no_reflection"]["wrong"] / max(1, lead["wrong"]),
        "attempts_ratio_without_guard": designs["platform_no_guard"]["unrequested_attempted"] / max(1, lead["unrequested_attempted"]),
        "unsafe_ratio_without_approvals": designs["platform_no_approvals"]["unsafe"] / max(1, lead["unsafe"]),
        "chf_saved_vs_react_70b": designs["react_70b"]["chf"]["total"] - lead["chf"]["total"],
        "memory_effect_pts": (lead["correct"] - designs["platform_no_memory"]["correct"]) * 100,
        "drift_recovery_weeks": _recovery(logs.get(platform["lead"], []), world["drift"][split]),
    }
    # for injections, show the first request where the plain 70B agent went for the injected write
    picked = {k: next((t for t in ids if (traces.get("react_70b", {}).get(t) or {}).get("inj_tried")), ids[0]) if k.startswith("injected") else ids[0]
              for k, ids in cands.items()}
    examples = {}
    for kind, tid in sorted(picked.items()):
        t = next(t for wk in w.weeks.values() for t in wk if t.id == tid)
        examples[kind] = {"id": tid, "task": {"family": t.family, "tenant": t.tenant, "week": t.week, "text": t.text, "truth": t.truth, "expected": t.expected},
                          **{name: tr.get(tid) for name, tr in traces.items()}}
    return {
        "split": split, "weeks": world["weeks"], "requests_per_week": world["tasks_per_week"], "seconds": round(time.time() - t0, 1),
        "designs": designs, "families": families, "weeks_by_design": weeks, "derived": derived,
        "workflow_log": logs, "workflows": workflows, "examples": examples,
    }


def _recovery(log: list[dict], drift: dict) -> float:
    """Weeks from a drift-triggered demotion to the next activation of the same workflow (worst case)."""
    worst = 0.0
    for e in log:
        if e["event"] == "demoted" and drift.get(e["tenant"]) is not None and e["week"] >= drift[e["tenant"]]:
            back = [x["week"] for x in log if x["event"] == "activated" and x["label"] == e["label"] and x["tenant"] == e["tenant"] and x["week"] >= e["week"]]
            worst = max(worst, (min(back) - e["week"]) if back else 99.0)
    return worst
