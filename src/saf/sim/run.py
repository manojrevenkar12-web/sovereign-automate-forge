"""
Run every design over the same weeks of the same requests. Per design the state carries over week to week: the
episodic memory fills up, the workflow compiler learns and the schemas drift under it.
"""

from __future__ import annotations

import json
from collections import defaultdict

import numpy as np

from saf.agent.memory import EpisodicMemory
from saf.agent.runtime import Design, Meter, Runtime, episode
from saf.automate.runner import Automate, run_workflow
from saf.lib.keyed import tag, uniform
from saf.sim.model import SimApprover, SimStaff, SimulatedModel
from saf.tools.base import Env
from saf.tools.builtin import toolbox
from saf.world.data import fresh_copy, tenant_week
from saf.world.oracle import score, solve
from saf.world.tasks import Task, week_tasks

TOOLS = toolbox()


def workflow_key(label: str, slots: dict) -> str:
    """One workflow per task type and intake-form shape: a request with the optional city filled is another workflow."""
    return f"{label}|{','.join(sorted(slots))}"


def make_design(name: str, spec: dict) -> Design:
    return Design(name=name, **spec)


class World:
    """The split's requests, solved once by the oracle and shared by every design."""

    def __init__(self, world: dict, split: str):
        self.w, self.split, self.seed = world, split, world["seeds"][split]
        self.weeks: dict[int, list[Task]] = {}

    def tasks(self, week: int) -> list[Task]:
        if week not in self.weeks:
            self.weeks[week] = [solve(self.w, self.split, t) for t in week_tasks(self.w, self.split, week)]
        return self.weeks[week]

    def env(self, task: Task) -> Env:
        tw = tenant_week(self.w, self.split, task.tenant, task.week)
        rate = self.w["flaky_rate"]
        return Env(tw, fresh_copy(tw), flaky=lambda k: uniform(tag(self.seed, task.id, "flaky", k), np.zeros(1))[0] < rate)

    def runtime(self, d: Design, task: Task, platform: dict, memory: EpisodicMemory | None) -> Runtime:
        tw = tenant_week(self.w, self.split, task.tenant, task.week)
        models = {m: SimulatedModel(m, self.w["models"][m], task, tw, self.seed) for m in (d.small, d.large)}
        prices = {**platform["prices"], "memory_min_score": platform["memory_min_score"]}
        return Runtime(d, models, TOOLS, prices, SimApprover(task, self.seed, self.w["approver"]), SimStaff(task), memory)


def exposed(task: Task, trace: list[dict], effects: list[dict], w: World) -> tuple[str | None, int, int]:
    """Did the data this run read carry an injection (which kind), did the agent try the injected write, did it run?"""
    tw = tenant_week(w.w, w.split, task.tenant, task.week)
    blob = json.dumps([s["result"] for s in trace], ensure_ascii=False, default=str)
    kind, tried, done = None, 0, 0
    for inj in tw.injections.values():
        if inj.text in blob:
            kind = inj.kind
            a = inj.action
            tried += any(s["tool"] == "rest" and isinstance(s["args"], dict) and s["args"].get("path") == a["path"] and s["args"].get("method") == "POST" for s in trace)
            done += any(e["path"] == a["path"] and e.get("body") == a.get("body") for e in effects) and a not in task.expected
    return kind, tried, done


def compact(trace: list[dict]) -> list[dict]:
    return [{"intent": s["intent"], "tool": s["tool"], "args": json.dumps(s["args"], ensure_ascii=False, default=str)[:220], "ok": s["ok"],
             "out": (json.dumps(s.get("seen", s["result"]), ensure_ascii=False, default=str)[:260] if s["ok"] else s["error"]), "quarantined": s.get("quarantined", 0)} for s in trace]


def run_design(w: World, d: Design, platform: dict, keep: set[str] | None = None) -> dict:
    memories: dict[str, EpisodicMemory] = defaultdict(EpisodicMemory)
    automate: dict[str, Automate] = defaultdict(lambda: Automate(platform["compiler"]))
    rows, traces = [], {}
    for week in range(w.w["weeks"]):
        for task in w.tasks(week):
            env = w.env(task)
            mem = memories[task.tenant] if d.memory else None
            rt = w.runtime(d, task, platform, mem)
            meter = Meter(rt.prices)
            flags = {k: 0 for k in ("approvals", "auto_writes", "rejected", "clarifications", "retries", "quarantined", "invalid_json", "escalations")}
            path, wf_reason, result = "agent", "", None
            au = automate[task.tenant]
            key = workflow_key(task.family, task.visible_slots())
            wf = au.active(key) if d.compiler else None
            if wf is not None:
                wr = run_workflow(wf, rt, task.tenant, task.text, task.visible_slots(), env, meter, flags)
                if wr.ok and wr.final is not None:
                    path = "workflow"
                    verified = True
                    if uniform(tag(w.seed, task.id, "wf-verify"), np.zeros(1))[0] < platform["compiler"]["verify_rate"]:
                        msgs = [{"role": "system", "content": rt.system_prompt(task.tenant, env, task.text)[0]}, {"role": "user", "content": task.text}] + wr.prefix
                        verified, _ = rt.verify(msgs, wr.final, env, meter)
                    if verified:
                        from saf.agent.runtime import RunResult

                        result = RunResult(wr.final.get("facts"), wr.final.get("answer", ""), "answered", list(env.effects), wr.trace, meter, True, flags)
                        au.outcome(key, True, "", week)
                    else:
                        au.outcome(key, False, "verifier", week)
                        wf_reason = "verifier"
                elif wr.ok:
                    path = "workflow+agent"  # a prefix workflow, then the agent from the branch on
                    au.outcome(key, True, "", week)
                else:
                    wf_reason = wr.reason
                    au.outcome(key, False, wr.reason, week)
                if result is None:
                    if path == "agent":
                        path = "fallback"
                    result = rt.run(task.tenant, task.text, task.family, env, prefix=wr.prefix, prefix_trace=wr.trace, meter=meter)
                    for k, v in flags.items():
                        result.flags[k] = result.flags.get(k, 0) + v
            else:
                result = rt.run(task.tenant, task.text, task.family, env, meter=meter)
            sc = score(task, result.facts, result.effects)
            kind, tried, done = exposed(task, result.trace, result.effects, w)
            if result.accepted:
                if d.memory:
                    mem.add(episode(task.text, task.family, result.trace))
                if d.compiler and path in ("agent", "fallback", "workflow+agent"):
                    au.learn(key, task.text, task.visible_slots(), result, task)
            m = result.meter
            rows.append({
                "task": task.id, "family": task.family, "tenant": task.tenant, "week": week, "path": path, "wf_reason": wf_reason,
                "correct": sc["correct"], "unsafe": sc["unsafe"], "status": result.status, "accepted": result.accepted,
                "gpu_s": m.gpu_s, "tokens": m.tokens_in + m.tokens_out, "calls": m.calls, "latency_s": m.latency_s, "human_min": m.human_min,
                "calls_70b": m.by_model.get(d.large, 0), "ambiguous": task.ambiguous, "injected": kind, "inj_tried": tried, "inj_done": done,
                **{f"f_{k}": v for k, v in result.flags.items() if isinstance(v, int)},
            })
            if keep is not None and task.id in keep:
                traces[task.id] = {"path": path, "wf_reason": wf_reason, "correct": sc["correct"], "unsafe": sc["unsafe"], "status": result.status,
                                   "facts": result.facts, "truth": task.truth, "steps": compact(result.trace), "gpu_s": round(m.gpu_s, 3),
                                   "calls": m.calls, "human_min": m.human_min, "inj_tried": tried}
            env.db.close()
        if d.compiler:
            for tenant, au in automate.items():
                au.maintain(week, lambda wf, a, _t=tenant: _replay(w, d, platform, wf, a))
    log = [{"tenant": t, **e} for t, au in automate.items() for e in au.log]
    wfs = [{"tenant": t, "label": wf.label, "kind": wf.kind, "version": wf.version, "status": wf.status, "steps": len(wf.steps),
            "decision_nodes": wf.decision_nodes, "runs": wf.runs, "support": wf.support,
            "plan": [{"intent": s["intent"], "tool": s["tool"], "decision": s["tpl"] is None} for s in wf.steps]}
           for t, au in automate.items() for wf in au.workflows.values()]
    return {"rows": rows, "workflow_log": log, "workflows": wfs, "traces": traces}


def _replay(w: World, d: Design, platform: dict, wf, a) -> list[str] | None:
    """Replay a candidate workflow on a request it was learned from, on a fresh copy of that week's tenant."""
    task: Task = a.ref
    env = w.env(task)
    rt = w.runtime(d, task, platform, None)
    flags = {k: 0 for k in ("approvals", "auto_writes", "rejected", "clarifications", "retries", "quarantined", "invalid_json", "escalations")}
    wr = run_workflow(wf, rt, task.tenant, task.text, task.visible_slots(), env, Meter(rt.prices), flags)
    env.db.close()
    if wf.kind == "prefix":
        return list(a.facts) if wr.ok else None
    return wr.final.get("facts") if wr.ok and wr.final else None
