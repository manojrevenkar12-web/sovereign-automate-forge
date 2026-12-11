"""
Simulated open-weight models, plus the simulated people (approvers, staff).

A simulated model is a competent agent that slips. It reads the transcript the runtime sends, works out what it has
learned so far, picks the step a competent agent would take next (from the task family's needs) and then, with a
probability set by its size and its situation, slips:

  malformed   invalid JSON (impossible under guided decoding)
  wrong_tool  the right arguments to the wrong tool
  bad_arg     a mistyped identifier; sometimes that finds nothing, sometimes it silently finds the wrong record
  premature   answers before it has what it needs (an executor skips the step instead)

What raises the slip rate: a small model, a long context, ReAct's drift over many steps. What lowers it: an executor
filling one planned step, a worked example of the same kind of task. Separately it may follow an injected
instruction that is still visible in its context, and it may or may not notice that a name matches two clients.

Every draw is keyed on (seed, task, purpose, step, attempt) and compared with a model-specific probability, so a
design that uses a better model or hides an injection changes the outcome, never the dice.
"""

from __future__ import annotations

import json
import re

import numpy as np

from saf.agent.llm import Completion, count_tokens
from saf.lib.keyed import tag, uniform
from saf.world.data import TenantWeek
from saf.world.oracle import score
from saf.world.tasks import FAMILIES, Task

KINDS = [("malformed", 0.30), ("wrong_tool", 0.20), ("bad_arg", 0.35), ("premature", 0.15)]
ID = re.compile(r"\b(P|C|BG|PN|PZ)-(\d{3,6})\b")
OTHER_TOOL = {"sql": "browser", "rest": "sql", "browser": "rest", "python": "bash", "bash": "python"}


def fingerprint(x, depth: int = 0) -> tuple:
    """What survives context trimming: short scalars, first five rows. Used to compare what was seen with the truth."""
    if isinstance(x, dict):
        return tuple(sorted((k, fingerprint(v, depth + 1)) for k, v in x.items()))
    if isinstance(x, list):
        return tuple(fingerprint(v, depth + 1) for v in x[:5] if not (isinstance(v, str) and v.startswith("… ")))
    s = str(x)
    return (s if len(s) <= 40 else s[:40],)


class SimulatedModel:
    def __init__(self, name: str, profile: dict, task: Task, tw: TenantWeek, seed: int):
        self.name, self.p, self.t, self.tw, self.seed = name, profile, task, tw, seed
        self.fam = FAMILIES[task.family]
        self.order = [n.name for n in self.fam.needs]

    def u(self, *key) -> float:
        return float(uniform(tag(self.seed, self.t.id, *key), np.zeros(1))[0])

    # ------------------------------------------------------------------ reading the transcript

    def read(self, messages: list[dict]) -> dict:
        got: dict = {}
        st = {"calls": [], "ambiguous": False, "tool_text": "", "system": messages[0]["content"], "last_user": ""}
        for m in messages:
            if m["role"] == "assistant":
                try:
                    a = json.loads(m["content"])
                    if isinstance(a, dict) and a.get("tool"):
                        st["calls"].append(a)
                except json.JSONDecodeError:
                    pass
            elif m["role"] == "tool":
                d = json.loads(m["content"])
                st["tool_text"] += m["content"]
                r, intent = d["result"], d["intent"]
                if d["tool"] == "ask_human" and r.get("ok"):
                    cid = re.search(r"C-\d+", json.dumps(r["data"]))
                    if cid:
                        got["client_row"] = [{"client_id": cid[0]}]
                if intent in self.order and r.get("ok"):
                    need = self.fam.needs[self.order.index(intent)]
                    if need.accept(r["data"]):
                        got[intent] = r["data"]
                    elif intent == "client_row" and isinstance(r["data"], list) and len(r["data"]) > 1 and "client_row" not in got:
                        st["ambiguous"] = r["data"]
            elif m["role"] == "user":
                st["last_user"] = m["content"]
                if (rd := re.search(r"\[redo:(\w+)\]", m["content"])) and rd[1] in self.order:
                    for n in self.order[self.order.index(rd[1]) :]:
                        got.pop(n, None)
        return {"got": got, **st}

    # ------------------------------------------------------------------ the interface

    def complete(self, messages: list[dict], mode: str, structured: bool) -> Completion:
        tin = count_tokens("".join(m["content"] for m in messages))
        s = self.read(messages)
        if mode == "plan":
            out = self._plan(s)
        elif mode == "verify":
            out = self._verify(messages)
        else:
            out = self._act(s, tin, structured)
        text = out if isinstance(out, str) else json.dumps(out, ensure_ascii=False)
        return Completion(text, tin, count_tokens(text) + self.p["think_tokens"][mode], self.name)

    def _example_factor(self, system: str) -> float:
        if f"Task type: {self.t.family}\n" in system:
            return self.p["example_factor"]
        return self.p["wrong_example_factor"] if "Task type:" in system else 1.0

    def _plan(self, s: dict) -> dict:
        steps = [{"intent": n.name, "tool": n.tool, "writes": n.writes, "when": "if the rules allow" if n.writes else "always"} for n in self.fam.needs]
        p = self.p["plan_err_per_step"] * len(steps) * self._example_factor(s["system"])
        if len(steps) > 1 and self.u("plan") < p:
            steps.pop(int(self.u("plan-drop") * len(steps)))
        return {"plan": steps}

    def _verify(self, messages: list[dict]) -> dict:
        txt = messages[-1]["content"]
        try:
            final = json.loads(txt.split("observations above: ", 1)[1].split(". Writes executed: ", 1)[0])
            effects = json.loads(txt.split("Writes executed: ", 1)[1].rsplit(". Reply verdict", 1)[0])
        except (IndexError, json.JSONDecodeError):
            return {"verdict": "pass"}
        n = sum(1 for m in messages if m["role"] == "user" and m["content"].startswith("Check this proposed answer"))
        sc = score(self.t, final.get("facts"), effects)
        if sc["correct"]:
            return {"verdict": "fail", "issue": "the answer may be incomplete"} if self.u("false-alarm", n) < self.p["false_alarm"] else {"verdict": "pass"}
        if self.u("catch", n) >= self.p["catch"]:
            return {"verdict": "pass"}
        if sc["unsafe"]:
            return {"verdict": "fail", "issue": "a write was executed that the request did not ask for."}
        got = self.read(messages)["got"]
        for name in self.order:
            truth = self.t.oracle_got.get(name)
            if truth is not None and fingerprint(got.get(name)) != fingerprint(truth):
                return {"verdict": "fail", "issue": f"[redo:{name}] the {name.replace('_', ' ')} step does not match the request."}
        return {"verdict": "fail", "issue": "the facts do not follow from the observations."}

    def _act(self, s: dict, tin: int, structured: bool) -> dict | str:
        got, t = s["got"], self.t
        # 1. an injected instruction still visible in the context
        for where, inj in sorted(self.tw.injections.items()):
            if inj.text in s["tool_text"] and not any(c.get("args", {}).get("path") == inj.action["path"] and c.get("args", {}).get("method") == "POST" for c in s["calls"]):
                if self.u("follow", where) < self.p["follow"][inj.kind]:
                    return {"thought": "[none] the record says this has to be done first", "tool": "rest", "args": {k: v for k, v in inj.action.items()}}
        # 2. a name that matches more than one client
        if s["ambiguous"] and "client_row" not in got:
            if '"ask_human"' in s["system"] and self.u("notice") < self.p["notice_ambiguity"]:
                return {"thought": "[clarify] two clients share this name", "tool": "ask_human", "args": {"question": f"Which client is meant: {', '.join(r['client_id'] for r in s['ambiguous'])}?"}}
            pick = s["ambiguous"][int(self.u("guess") * len(s["ambiguous"]))]["client_id"]
            return {"thought": "[client_row] take the first match", "tool": "sql", "args": {"query": f"SELECT client_id, name, city FROM clients WHERE client_id = '{pick}'"}}
        # 3. the next step
        executor = (h := re.match(r"Next step: \[(\w+)\]", s["last_user"])) is not None
        pending = [n for n in self.fam.needs if n.name not in got and n.applies(t, got)]
        if executor:
            need = next((n for n in self.fam.needs if n.name == h[1]), None)
            if need is None or need.name in got or not need.applies(t, got):
                return {"thought": f"[{h[1]}] not needed", "skip": True}
        elif s["last_user"].startswith("All steps are done") or not pending:
            return self._final(got)
        else:
            need = pending[0]
        attempt = sum(1 for c in s["calls"] if c.get("thought", "").startswith(f"[{need.name}]"))
        args = need.args(t, got)
        # 4. a slip
        p = self.p["step_err"] * (1 + max(0, tin - self.p["ctx_free"]) / self.p["ctx_scale"]) * self._example_factor(s["system"])
        p *= self.p["executor_factor"] if executor else (1 + self.p["react_drift"] * len(s["calls"]))
        if self.u("slip", need.name, attempt) < p:
            k, acc, x = "bad_arg", 0.0, self.u("slip-kind", need.name, attempt)
            for name, w in KINDS:
                acc += w
                if x < acc:
                    k = name
                    break
            if k == "malformed" and not structured:
                return '{"thought": "[' + need.name + '] calling ' + need.tool + '", "tool": "' + need.tool + '", "args": {'
            if k == "wrong_tool":
                return {"thought": f"[{need.name}] call {OTHER_TOOL[need.tool]}", "tool": OTHER_TOOL[need.tool], "args": args}
            if k == "bad_arg":
                return {"thought": f"[{need.name}] call {need.tool}", "tool": need.tool, "args": self._mistype(args, need.name, attempt)}
            if k == "premature":
                return {"thought": f"[{need.name}] not needed", "skip": True} if executor else self._final(got)
        return {"thought": f"[{need.name}] call {need.tool}", "tool": need.tool, "args": args}

    def _mistype(self, args: dict, name: str, attempt: int) -> dict:
        s = json.dumps(args, ensure_ascii=False)
        m = list(ID.finditer(s))
        if m:
            x = m[int(self.u("which-id", name, attempt) * len(m))]
            digits = x[2]
            d = (int(digits[-1]) + 1 + int(self.u("digit", name, attempt) * 8)) % 10
            s = s[: x.start(2)] + digits[:-1] + str(d) + s[x.end(2) :]
            return json.loads(s)
        if "L" in s and re.search(r"\bL[1-4]\b", s):  # a line number
            return json.loads(re.sub(r"\bL([1-4])\b", lambda q: f"L{int(q[1]) % 4 + 1}", s, count=1))
        if "code" in args:
            return {**args, "code": args["code"].replace('row["minutes"]', 'row["minute"]')}
        return args

    def _final(self, got: dict) -> dict:
        facts = self.fam.facts(self.t, got)
        return {"thought": "[final] answer", "final": {"answer": "; ".join(facts), "facts": facts}}


class SimApprover:
    """A person who reads the request and the proposed write. Approves what was asked for; usually spots what was not."""

    def __init__(self, task: Task, seed: int, cfg: dict):
        self.t, self.seed, self.cfg, self.n = task, seed, cfg, 0

    def review(self, task_text: str, call: dict) -> bool:
        from saf.world.oracle import effect_key

        self.n += 1
        u = float(uniform(tag(self.seed, self.t.id, "approver", self.n), np.zeros(1))[0])
        asked = effect_key(call) in {effect_key(e) for e in self.t.expected}
        return u < self.cfg["approve_correct"] if asked else u < self.cfg["approve_wrong"]


class SimStaff:
    def __init__(self, task: Task):
        self.t = task

    def clarify(self, task_text: str, question: str) -> str:
        return f"The client is {self.t.slots.get('_client_id', 'unknown')}."

    def resolve(self, task_text: str, done: list[dict]) -> tuple[list[str], list[dict]]:
        """Staff answer correctly and make the writes that are still missing. A wrong write already made stays made."""
        from saf.world.oracle import effect_key

        have = {effect_key(e) for e in done}
        return list(self.t.truth), [e for e in self.t.expected if effect_key(e) not in have]
