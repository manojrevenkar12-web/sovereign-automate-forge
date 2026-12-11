"""
Running a workflow, and the life of workflows for one tenant.

A workflow step runs through the same `Runtime.execute` as an agent step, so approvals, guards and traces are the
same; only the model is gone. Each step is checked: the arguments must render (an API that renamed a field breaks
the template loudly), the tool must succeed, and a result that was never empty in training must not be empty now.
Any failure hands the request to the agent *with the steps already done*, so no work is repeated.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass, field

from saf.agent.runtime import Meter, RunResult, Runtime
from saf.automate.compiler import Accepted, TemplateError, Workflow, clean, compile_label, render
from saf.tools.base import Env


@dataclass
class WorkflowRun:
    ok: bool
    reason: str
    prefix: list[dict]  # assistant/tool messages for the steps that ran, ready for the agent to continue from
    trace: list[dict]
    final: dict | None = None


def run_workflow(wf: Workflow, rt: Runtime, tenant: str, task_text: str, slots: dict, env: Env, meter: Meter, flags: dict) -> WorkflowRun:
    results: dict = {}
    prefix: list[dict] = []
    trace: list[dict] = []
    system, _ = rt.system_prompt(tenant, env, task_text)
    for step in wf.steps:
        if step["tpl"] is None:  # decision node: the small model fills this one step
            msgs = [{"role": "system", "content": system}, {"role": "user", "content": task_text}] + prefix
            msgs.append({"role": "user", "content": f"Next step: [{step['intent']}] with {step['tool']}. Reply skip=true if it is not needed."})
            c = rt.models[rt.d.small].complete(msgs, "act", rt.d.structured)
            meter.model(c)
            try:
                a = json.loads(c.text)
            except json.JSONDecodeError:
                return WorkflowRun(False, "decision node gave no action", prefix, trace)
            if a.get("skip"):
                continue
            args, tool = a.get("args", {}), a.get("tool", step["tool"])
            if tool != step["tool"]:
                return WorkflowRun(False, "decision node chose another tool", prefix, trace)
        else:
            try:
                args, tool = render(step["tpl"], slots, results), step["tool"]
            except TemplateError as e:
                return WorkflowRun(False, f"template: {e}", prefix, trace)
        prefix.append({"role": "assistant", "content": json.dumps({"thought": f"[{step['intent']}] workflow {wf.label} v{wf.version}", "tool": tool, "args": args}, ensure_ascii=False)})
        tmsg = rt.execute(env, task_text, step["intent"], tool, args, meter, trace, flags)
        prefix.append(tmsg)
        last = trace[-1]
        if not last["ok"]:
            return WorkflowRun(False, f"step {step['intent']}: {last['error']}", prefix, trace)
        if step["nonempty"] and last["result"] in (None, [], {}, ""):
            return WorkflowRun(False, f"step {step['intent']}: empty result", prefix, trace)
        if step.get("single_row") and not (isinstance(last["result"], list) and len(last["result"]) == 1):
            return WorkflowRun(False, f"step {step['intent']}: expected exactly one row", prefix, trace)
        results[step["intent"]] = last["result"]
    if wf.kind == "prefix":
        return WorkflowRun(True, "prefix done", prefix, trace)
    msgs = [{"role": "system", "content": system}, {"role": "user", "content": task_text}] + prefix + [{"role": "user", "content": "All steps are done. Give the final answer."}]
    c = rt.models[rt.d.small].complete(msgs, "act", rt.d.structured)
    meter.model(c)
    try:
        final = json.loads(c.text).get("final")
    except json.JSONDecodeError:
        final = None
    if not isinstance(final, dict):
        return WorkflowRun(False, "no final answer", prefix, trace)
    return WorkflowRun(True, "done", prefix, trace, final)


@dataclass
class Automate:
    """Workflows for one tenant: learn from accepted runs, replay before activation, demote on repeated failure."""

    cfg: dict
    accepted: dict[str, list[Accepted]] = field(default_factory=dict)
    since: dict[str, int] = field(default_factory=dict)  # learn only from runs after the last demotion
    workflows: dict[str, Workflow] = field(default_factory=dict)
    log: list[dict] = field(default_factory=list)
    tried: dict[str, int] = field(default_factory=dict)  # accepted runs seen at the last compile attempt

    def learn(self, label: str, task_text: str, slots: dict, result: RunResult, ref) -> None:
        steps = clean(result.trace)
        if steps and result.facts:
            self.accepted.setdefault(label, []).append(Accepted(task_text, slots, steps, list(result.facts), ref))

    def active(self, label: str) -> Workflow | None:
        w = self.workflows.get(label)
        return w if w is not None and w.status == "active" else None

    def outcome(self, label: str, ok: bool, reason: str, week: int) -> None:
        w = self.workflows[label]
        w.runs += 1
        if ok:
            w.failures = 0
            return
        w.failures += 1
        if w.failures >= self.cfg["demote_after"]:
            w.status = "demoted"
            self.since[label] = len(self.accepted.get(label, []))
            self.log.append({"week": week, "label": label, "event": "demoted", "version": w.version, "reason": reason})

    def maintain(self, week: int, replay: Callable[[Workflow, Accepted], list[str] | None]) -> None:
        """End of week: compile task types without an active workflow, replay, activate."""
        for label, acc in self.accepted.items():
            if self.active(label):
                continue
            if self.tried.get(label) == len(acc):
                continue
            self.tried[label] = len(acc)
            fresh = acc[self.since.get(label, 0) :][-self.cfg["window"] :]
            wf = compile_label(label, fresh, self.cfg["min_support"], self.cfg["share"], self.cfg["agree"])
            if wf is None:
                continue
            old = self.workflows.get(label)
            wf.version = (old.version + 1) if old else 1
            sample = fresh[-self.cfg["replay"] :]
            passed = sum(1 for a in sample if (got := replay(wf, a)) is not None and sorted(map(str.lower, got)) == sorted(map(str.lower, a.facts)))
            if passed >= self.cfg["replay_pass"] * len(sample):
                wf.status = "active"
                self.workflows[label] = wf
                self.log.append({"week": week, "label": label, "event": "activated", "version": wf.version, "kind": wf.kind,
                                 "steps": len(wf.steps), "decision_nodes": wf.decision_nodes, "replay": f"{passed}/{len(sample)}"})
            else:
                self.log.append({"week": week, "label": label, "event": "replay_failed", "version": wf.version, "replay": f"{passed}/{len(sample)}"})
