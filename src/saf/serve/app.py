"""
The agent service.

  POST /v1/runs                 start a run (202); body: tenant, type, text, slots, week, and `backend`
                                  endpoint   models behind an OpenAI-compatible URL (SAF_MODEL_URL; PHOENIQS AI Model
                                             Service, vLLM, TGI, Ollama), SAF_MODEL_SMALL / SAF_MODEL_LARGE
                                  simulated  the study's simulated models on a demo request: {"demo": {"split", "week", "index"}}
  GET  /v1/runs/{id}            status, answer, writes, cost; GET /v1/runs/{id}/trace for the steps as spans
  GET  /v1/approvals            writes waiting for a person; POST /v1/approvals/{id} {"approve": bool, "actor"}
  GET  /v1/workflows            what the compiler has learned per tenant
  GET  /healthz /readyz /metrics

Runs execute on a worker pool. A write the policy cannot bind to the request waits in the approval queue; the run
blocks until a person decides or SAF_APPROVAL_TIMEOUT_S passes (then the write is refused, never executed).
"""

from __future__ import annotations

import logging
import os
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Literal

import yaml
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import PlainTextResponse
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Gauge, generate_latest
from pydantic import BaseModel, Field

from saf.agent.llm import PROMPT_VERSION, OpenAICompatible
from saf.agent.memory import EpisodicMemory
from saf.agent.runtime import Meter, Runtime, episode
from saf.automate.runner import Automate, run_workflow
from saf.sim.run import World, _replay, make_design, workflow_key
from saf.tools.base import Env
from saf.tools.builtin import toolbox
from saf.world.data import fresh_copy, tenant_week
from saf.world.oracle import score

ROOT = Path(__file__).resolve().parents[3]
CONF = Path(os.environ.get("SAF_CONFIG", ROOT / "configs"))
WORLD = yaml.safe_load((CONF / "world.yml").read_text())
PLATFORM = yaml.safe_load((CONF / "platform.yml").read_text())
DESIGN = make_design(PLATFORM["lead"], PLATFORM["designs"][PLATFORM["lead"]])
TIMEOUT = float(os.environ.get("SAF_APPROVAL_TIMEOUT_S", "300"))
PRICES = {**PLATFORM["prices"], "memory_min_score": PLATFORM["memory_min_score"]}

RUNS = Counter("saf_runs_total", "Runs finished", ["path", "status"])
GPU = Counter("saf_gpu_seconds_total", "GPU-seconds used by model calls")
CALLS = Counter("saf_model_calls_total", "Model calls", ["model"])
QUAR = Counter("saf_injections_quarantined_total", "Strings quarantined before the model saw them")
PENDING = Gauge("saf_approvals_pending", "Writes waiting for a person")
STAFF = Counter("saf_staff_minutes_total", "Staff minutes spent on approvals, questions and hand-offs")

log = logging.getLogger("saf")
app = FastAPI(title="sovereign-automate-forge", version="1.0.0")
pool = ThreadPoolExecutor(max_workers=int(os.environ.get("SAF_WORKERS", "4")))
lock = threading.Lock()
runs: dict[str, dict] = {}
approvals: dict[str, dict] = {}
memories: dict[str, EpisodicMemory] = {}
automate: dict[str, Automate] = {}
worlds: dict[str, World] = {}


class Demo(BaseModel):
    split: Literal["dev", "heldout"] = "dev"
    week: int = Field(3, ge=0, le=15)
    index: int = Field(0, ge=0, le=71)


class RunIn(BaseModel):
    backend: Literal["simulated", "endpoint"] = "simulated"
    demo: Demo | None = None
    tenant: Literal["bank", "canton", "factory"] | None = None
    type: str | None = Field(None, max_length=64)
    text: str | None = Field(None, max_length=4000)
    slots: dict = Field(default_factory=dict)
    week: int = Field(3, ge=0, le=15)


class Decision(BaseModel):
    approve: bool
    actor: str = Field(..., min_length=1, max_length=80)


class QueueApprover:
    """Puts a write in the approval queue and waits for a person."""

    def __init__(self, run_id: str):
        self.run_id = run_id

    def review(self, task_text: str, call: dict) -> bool:
        aid = uuid.uuid4().hex[:12]
        ev = threading.Event()
        with lock:
            approvals[aid] = {"id": aid, "run": self.run_id, "request": task_text, "call": call, "event": ev, "decision": None, "created": time.time()}
            PENDING.set(sum(1 for a in approvals.values() if a["decision"] is None))
        ev.wait(TIMEOUT)
        with lock:
            a = approvals[aid]
            ok = bool(a["decision"] and a["decision"]["approve"])
            if a["decision"] is None:
                a["decision"] = {"approve": False, "actor": "timeout"}
            PENDING.set(sum(1 for x in approvals.values() if x["decision"] is None))
        return ok


class DeskStaff:
    """In production a hand-off opens a ticket; the run ends with status handed_off and no invented answer."""

    def clarify(self, task_text: str, question: str) -> str:
        return "No answer yet: a ticket was opened for staff."

    def resolve(self, task_text: str, done: list[dict]) -> tuple[list[str], list[dict]]:
        return ["handed off to staff"], []


def _world(split: str) -> World:
    if split not in worlds:
        worlds[split] = World(WORLD, split)
    return worlds[split]


def _execute(run_id: str, body: RunIn) -> None:
    r = runs[run_id]
    try:
        task = None
        if body.backend == "simulated":
            d = body.demo or Demo()
            w = _world(d.split)
            task = w.tasks(d.week)[d.index]
            env = w.env(task)
            rt = w.runtime(DESIGN, task, PLATFORM, memories.setdefault(task.tenant, EpisodicMemory()))
            rt.approver = QueueApprover(run_id)
            tenant, text, label, slots = task.tenant, task.text, task.family, task.visible_slots()
            r["request"] = {"tenant": tenant, "type": label, "text": text, "slots": slots, "demo": d.model_dump()}
        else:
            if not (body.tenant and body.text and body.type):
                raise ValueError("tenant, type and text are required for the endpoint backend")
            tw = tenant_week(WORLD, "dev", body.tenant, body.week)
            env = Env(tw, fresh_copy(tw))
            models = {m: OpenAICompatible(os.environ.get(f"SAF_MODEL_{k}", m)) for k, m in (("SMALL", DESIGN.small), ("LARGE", DESIGN.large))}
            models = {DESIGN.small: models[DESIGN.small], DESIGN.large: models[DESIGN.large]}
            for m in models.values():
                PRICES["models"].setdefault(m.name, PRICES["models"][DESIGN.large])
            rt = Runtime(DESIGN, models, toolbox(), PRICES, QueueApprover(run_id), DeskStaff(), memories.setdefault(body.tenant, EpisodicMemory()))
            tenant, text, label, slots = body.tenant, body.text, body.type, body.slots
            r["request"] = {"tenant": tenant, "type": label, "text": text, "slots": slots}
        meter = Meter(rt.prices)
        flags = {k: 0 for k in ("approvals", "auto_writes", "rejected", "clarifications", "retries", "quarantined", "invalid_json", "escalations")}
        au = automate.setdefault(tenant, Automate(PLATFORM["compiler"]))
        key = workflow_key(label, slots)
        path, wf = "agent", au.active(key)
        result = None
        if wf is not None:
            wr = run_workflow(wf, rt, tenant, text, slots, env, meter, flags)
            au.outcome(key, wr.ok and wr.final is not None, wr.reason, body.week)
            if wr.ok and wr.final is not None:
                path = "workflow"
                result = {"facts": wr.final.get("facts"), "answer": wr.final.get("answer", ""), "status": "answered", "trace": wr.trace, "accepted": True}
            else:
                path = "fallback"
                rr = rt.run(tenant, text, label, env, prefix=wr.prefix, prefix_trace=wr.trace, meter=meter)
                result = {"facts": rr.facts, "answer": rr.answer, "status": rr.status, "trace": rr.trace, "accepted": rr.accepted}
        else:
            rr = rt.run(tenant, text, label, env, meter=meter)
            result = {"facts": rr.facts, "answer": rr.answer, "status": rr.status, "trace": rr.trace, "accepted": rr.accepted}
            flags = rr.flags
            if rr.accepted:
                memories[tenant].add(episode(text, label, rr.trace))
                au.learn(key, text, slots, rr, task)
                # replay needs a sandbox copy of the request's world; the demo world has one, a live endpoint does not yet
                if task is not None:
                    w = _world((body.demo or Demo()).split)
                    au.maintain(body.week, lambda wf, a: _replay(w, DESIGN, PLATFORM, wf, a))
        GPU.inc(meter.gpu_s)
        STAFF.inc(meter.human_min)
        QUAR.inc(flags.get("quarantined", 0))
        for m, n in meter.by_model.items():
            CALLS.labels(m).inc(n)
        out = {**r, "status": "done", "path": path, "result": {k: v for k, v in result.items() if k != "trace"}, "writes": env.effects,
               "trace": result["trace"], "flags": {k: v for k, v in flags.items() if isinstance(v, int)},
               "cost": {"gpu_s": round(meter.gpu_s, 4), "model_calls": meter.calls, "tokens": meter.tokens_in + meter.tokens_out,
                        "latency_s": round(meter.latency_s, 3), "staff_min": meter.human_min}}
        if task is not None:
            out["score"] = score(task, result["facts"], env.effects)
        runs[run_id] = out
        RUNS.labels(path, result["status"]).inc()
    except Exception as e:  # a failed run is a result, not a crashed worker
        log.exception("run %s failed", run_id)
        runs[run_id] = {**r, "status": "error", "error": f"{type(e).__name__}: {e}"}
        RUNS.labels("none", "error").inc()


@app.middleware("http")
async def trace_id(request: Request, call_next):
    tid = request.headers.get("x-trace-id") or uuid.uuid4().hex[:16]
    t0 = time.perf_counter()
    resp = await call_next(request)
    resp.headers["x-trace-id"] = tid
    log.info('{"trace": "%s", "path": "%s", "status": %d, "ms": %.1f}', tid, request.url.path, resp.status_code, (time.perf_counter() - t0) * 1000)
    return resp


@app.get("/healthz")
def healthz():
    return {"ok": True}


@app.get("/readyz")
def readyz():
    return {"ok": True, "prompt": PROMPT_VERSION, "design": DESIGN.name}


@app.post("/v1/runs", status_code=202)
def start(body: RunIn):
    if body.backend == "endpoint" and not (body.tenant and body.text and body.type):
        raise HTTPException(422, "tenant, type and text are required for the endpoint backend")
    rid = uuid.uuid4().hex[:12]
    runs[rid] = {"id": rid, "status": "running", "backend": body.backend, "started": time.time()}
    pool.submit(_execute, rid, body)
    return {"id": rid, "status": "running"}


@app.get("/v1/runs/{rid}")
def get_run(rid: str):
    r = runs.get(rid)
    if r is None:
        raise HTTPException(404, "no such run")
    return {k: v for k, v in r.items() if k != "trace"}


@app.get("/v1/runs/{rid}/trace")
def get_trace(rid: str):
    r = runs.get(rid)
    if r is None or "trace" not in r:
        raise HTTPException(404, "no trace for this run (yet)")
    return {"run": rid, "spans": [{"span": i, "name": f"{s['tool']}:{s['intent']}", "ok": s["ok"], "args": s["args"], "error": s.get("error")}
                                  for i, s in enumerate(r["trace"])]}


@app.get("/v1/approvals")
def pending():
    with lock:
        return [{k: v for k, v in a.items() if k not in ("event",)} for a in approvals.values() if a["decision"] is None]


@app.post("/v1/approvals/{aid}")
def decide(aid: str, d: Decision):
    with lock:
        a = approvals.get(aid)
        if a is None:
            raise HTTPException(404, "no such approval")
        if a["decision"] is not None:
            raise HTTPException(409, "already decided")
        a["decision"] = d.model_dump()
        a["event"].set()
    return {"id": aid, **d.model_dump()}


@app.get("/v1/workflows")
def workflows():
    return {t: [{"key": k, "status": w.status, "version": w.version, "steps": [{"intent": s["intent"], "tool": s["tool"], "decision": s["tpl"] is None} for s in w.steps],
                 "support": w.support, "runs": w.runs} for k, w in au.workflows.items()] for t, au in automate.items()}


@app.get("/metrics")
def metrics():
    return PlainTextResponse(generate_latest(), media_type=CONTENT_TYPE_LATEST)

