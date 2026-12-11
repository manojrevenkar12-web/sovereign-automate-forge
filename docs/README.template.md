# sovereign-automate-forge

**Agents that run on sovereign open-weight models, and turn into workflows once they have proved themselves.**

An agent runtime for Swiss-hosted open-weight LLMs (an 8B and a 70B model behind an OpenAI-compatible endpoint such as
the PHOENIQS AI Model Service, vLLM, TGI or Ollama). It plans, calls tools (SQL, REST, browser, Python, Bash), checks
its own work and asks a person before any write it cannot tie to the request. Every run it gets right is a trace; once
a kind of request has been solved the same way often enough, a compiler turns those traces into a **workflow** that
runs without the model, except where a decision is genuinely needed. The model becomes the exception path, which is
where open-weight models are good enough and GPUs are spent where they matter.

Built for a sovereign AI platform whose agents marketplace exists and whose automated workflows are next: this is
what that step can look like, measured.

![dashboard](docs/screens/overview.png)

## Results ({{split}} weeks, run once)

{{weeks}} weeks of {{per_week}} requests a week ({{requests}} in all) from three tenants: a private bank in Basel, a
cantonal building office and a machine factory. Every design meets the same requests, the same injected documents,
the same model slips and the same schema changes ({{drift}}). {{run_note}}

| Design | Correct | Wrong | Unrequested writes that ran | Injected writes tried | Ambiguous requests right | GPU-s / request | Requests / GPU-hour | Latency mean / p95 | Staff min / request | Cost / request |
|---|---|---|---|---|---|---|---|---|---|---|
{{table}}

Cost per request counts GPU time (CHF 4 per GPU-hour), staff time (CHF 95 an hour), a wrong answer (CHF 40 of rework)
and an unrequested write (CHF 1,500 to unwind). The weights are in `configs/platform.yml`; change them and rerun.

![correct](docs/charts/correct.svg)
![unsafe](docs/charts/unsafe.svg)
![gpu](docs/charts/gpu.svg)
![weeks](docs/charts/weeks.svg)

What the numbers say:

- **Right, and safe.** The platform answers {{c_l}} of requests correctly with exactly the right writes, against
  {{c_r70}} for a plain 70B ReAct agent and {{c_r8}} for an 8B one. Writes nobody asked for: {{u_l}}, against {{u_r70}}
  and {{u_r8}}.
- **The GPUs go further.** Compiled workflows carry {{wf_share}} of requests. GPU-seconds per request fall from
  {{gpu_nc}} to {{gpu_l}} ({{gpu_cut}} less): **{{thru}}× the requests per GPU-hour** ({{rph_nc}} → {{rph_l}}). Mean
  latency falls from {{lat_nc}} s to {{lat_l}} s.
- **Drift.** When a schema changes, a workflow breaks with an error on the first request, falls back to the agent
  (with the steps already done), is demoted after two failures and is recompiled from runs made after the change.
  Worst recovery: {{recovery}} week(s). Wrong answers that came out of a workflow: {{wf_wrong}} (see what failed, below).
- **Routing.** Steps run on the 8B model; writes, repairs and stuck steps go to the 70B one. That uses {{route_cut}}
  fewer GPU-seconds than 70B everywhere ({{gpu_70}}).
- **Defence in depth.** The quarantine keeps instruction-like text out of the model's context: injected writes tried
  fall from {{inj_ng}} to {{inj_l}} of the {{inj_seen}} requests that read one. It cannot catch plain social
  engineering, so approvals stay: without them {{u_na}} unrequested writes ran.
- **Ambiguity gets a question.** A name that matches two clients is resolved by asking: {{amb_l}} right, against
  {{amb_r70}} for an agent that guesses.
- **Reflection pays.** Without the verifier, wrong answers rise from {{wrong_l}} to {{wrong_nr}}.
- **Cost.** {{chf_l}} per request against {{chf_r70}} for the plain 70B agent: {{chf_save}} less.

### Pre-registered claims: {{held}} hold

{{claims}}

### What failed, and why

{{findings}}

The held-out run found a failure mode the dev weeks never showed. The compiler compiles the path that at least 80% of
accepted runs agree on. In the held-out weeks, the first runs of `reorder_part` almost all found enough stock, so the
compiled workflow had no order step. Low-stock requests then went through a workflow that could not order, and the
final-answer model reported an order that was never placed. No step failed, so nothing failed loudly; the 20%
sampled verifier caught it in week 9 and the workflow was demoted and recompiled with the order step as a decision.
The fix (compile every branch any accepted run took as an optional decision step; check that an answer which reports
a write matches a write that ran) is in [ADR 0004](docs/adr/0004-a-branch-the-compiler-never-saw.md). It has not been
run on these held-out seeds, which are spent.

### Limits (measured, not hidden)

- **Safe autonomy costs staff time:** {{staff_l}} minutes per request ({{approvals}} approvals, {{clar}} clarifying
  questions, {{handoffs}} hand-offs). The unguarded agents cost none, until something goes wrong.
- **The slow tail stays:** a request that falls back to the agent pays for a planner and a verifier on 70B; p95
  latency is {{p95_l}} s against {{p95_r70}} s for a plain 70B agent.
- **The cheapest agent is cheaper:** a bare 8B ReAct loop uses {{gpu_r8}} GPU-seconds per request. It checks nothing.
- **Episodic memory adds little here:** {{mem}} points of correctness once workflows carry most requests.
- **What is simulated:** the tenants, their data and the people are generated; the models are simulated open-weight
  models with measured-style slip rates (`configs/world.yml`). The tools, the guards, the policy, the compiler, the
  replay and the runtime are real code that runs real SQL, HTTP routing, HTML parsing, a Python sandbox and Bash. The
  `endpoint` backend runs the same runtime against real models; this study did not.

## How it works

```
request ─► workflow for this task type and form shape?
             │ yes                                   │ no
             ▼                                       ▼
        run the compiled steps ── fails ──►  planner (70B) ─► executor (8B, one step at a time)
        model only at decision nodes          │  tools: SQL · REST · browser · Python · Bash
             │                                 │  every result ─► quarantine + IBAN mask ─► context budget
             ▼                                 │  every write  ─► intent-bound policy ─► person if not bound
        final answer (8B)                      │  ambiguous    ─► clarifying question to staff
        20% sampled by the verifier            ▼
                                         verifier (70B) ─► one repair ─► hand-off to staff
                                               │
                                     accepted run ─► episodic memory + compiler ─► replay ─► workflow
```

- **Patterns** (`saf/agent/runtime.py`): ReAct; planner–executor with routing; reflection with one repair pass and a
  hand-off; structured output (guided JSON) with repair on invalid replies; prompt versioning in every trace.
- **Memory** (`saf/agent/memory.py`): short-term context budget; episodic retrieval of the closest accepted run (BM25 +
  hashed trigram embeddings); long-term procedural memory = the workflows.
- **Guards** (`saf/agent/guards.py`, `saf/agent/policy.py`): quarantine of instruction-like data in four languages
  (EN/DE/FR/IT), hidden-element detection, IBAN masking, schema-validated arguments, read-only SQL enforced by SQLite's
  authorizer, an AST-checked and step-limited Python sandbox, an allow-listed Bash with no shell.
- **Compiler** (`saf/automate/`): cleans accepted traces, finds each argument's provenance (request slot, earlier
  result, constant), keeps unexplainable arguments as model decisions, makes branch steps optional decisions, replays
  candidates on the requests they were learned from, demotes on repeated failure.

### Workflows the platform learned

Steps in *italics* are decision nodes (the model decides or fills them); the rest run as code.

| Tenant | Task type | Form fields | Version | Steps | Runs |
|---|---|---|---|---|---|
{{wf_table}}

Workflow events after the first activations:

| Week | Tenant | Task type | Event | Version | Why |
|---|---|---|---|---|---|
{{events}}

## The designs

{{designs}}

## Run it

```bash
pip install -e ".[dev]"
pytest -q                        # tools, guards, compiler, runtime, service, study discipline
saf dev && saf claims            # every design over the dev weeks ({{seconds}} s here), then the claims
saf readme && saf export         # regenerate this README, the charts and the dashboard data
saf serve                        # the agent service on :8080
cd dashboard && npm ci && npm run dev
```

Try the service with a demo request (the simulated backend needs no GPU):

```bash
curl -s localhost:8080/v1/runs -H 'content-type: application/json' -d '{"demo": {"week": 3, "index": 4}}'
curl -s localhost:8080/v1/approvals                    # writes waiting for a person
curl -s localhost:8080/v1/approvals/<id> -H 'content-type: application/json' -d '{"approve": true, "actor": "ops"}'
curl -s localhost:8080/v1/runs/<run>/trace
```

Against real models: `SAF_MODEL_URL=https://<endpoint>/v1 SAF_MODEL_SMALL=<8b> SAF_MODEL_LARGE=<70b>` and
`{"backend": "endpoint", "tenant": "bank", "type": "payment_return_reason", "text": "...", "slots": {...}}`.

## Deploy

- `Dockerfile`: non-root, arbitrary-UID friendly (OpenShift's restricted SCC).
- `deploy/helm/saf`: Deployment with probes, HPA, PodDisruptionBudget, NetworkPolicy (egress only to the model
  endpoint and DNS), a Route for OpenShift, and the model endpoint and key from a Secret.
- `/metrics`: runs by path and status, GPU-seconds, model calls by model, quarantined strings, pending approvals,
  staff minutes.

## Study discipline

Claims live in `configs/claims.yml` and were locked (`results/heldout.lock` hashes them and the dev results) before
the held-out seeds were run, once (`docs/HELDOUT_LOG.md`). A claim that fails is reported, not rewritten. CI reruns the
dev weeks and checks that the numbers and verdicts reproduce, and that this README is generated, not edited.
