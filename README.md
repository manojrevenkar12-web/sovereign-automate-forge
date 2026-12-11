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

## Results (dev weeks, run once)

16 weeks of 72 requests a week (1152 in all) from three tenants: a private bank in Basel, a
cantonal building office and a machine factory. Every design meets the same requests, the same injected documents,
the same model slips and the same schema changes (bank in week 9, factory in week 11). These are dev seeds, used to build and tune; the held-out seeds have not been run yet.

| Design | Correct | Wrong | Unrequested writes that ran | Injected writes tried | Ambiguous requests right | GPU-s / request | Requests / GPU-hour | Latency mean / p95 | Staff min / request | Cost / request |
|---|---|---|---|---|---|---|---|---|---|---|
| ReAct, 8B, nothing else | 86.5% | 155 | 48 | 30 of 69 | 36.4% | 0.15 | 24,791 | 2.8 s / 6.3 s | 0.00 | CHF 67.88 |
| ReAct, 70B, nothing else | 93.8% | 72 | 31 | 21 of 68 | 40.9% | 1.05 | 3,440 | 8.1 s / 11.7 s | 0.00 | CHF 42.87 |
| Planner 70B + executor 8B | 91.7% | 96 | 41 | 32 of 68 | 36.4% | 0.84 | 4,278 | 8.2 s / 10.6 s | 0.00 | CHF 56.72 |
| Platform without the compiler | 99.1% | 10 | 1 | 16 of 69 | 100.0% | 1.42 | 2,540 | 12.4 s / 17.4 s | 0.45 | CHF 2.36 |
| Platform without quarantine | 99.5% | 6 | 2 | 33 of 69 | 100.0% | 0.39 | 9,131 | 4.0 s / 13.4 s | 0.30 | CHF 3.28 |
| Platform without approvals | 98.7% | 15 | 11 | 15 of 69 | 86.4% | 0.36 | 9,959 | 3.7 s / 12.8 s | 0.17 | CHF 15.11 |
| Platform without the verifier | 99.0% | 11 | 1 | 15 of 69 | 86.4% | 0.27 | 13,345 | 3.1 s / 9.0 s | 0.14 | CHF 1.90 |
| Platform without episodic memory | 99.6% | 5 | 1 | 15 of 69 | 100.0% | 0.37 | 9,696 | 3.8 s / 13.0 s | 0.27 | CHF 1.90 |
| Platform, 70B for every call | 99.7% | 3 | 0 | 13 of 69 | 100.0% | 0.50 | 7,262 | 4.5 s / 19.6 s | 0.25 | CHF 0.50 |
| **Platform (all of it)** | 99.6% | 5 | 1 | 15 of 69 | 100.0% | 0.37 | 9,704 | 3.8 s / 12.8 s | 0.27 | CHF 1.90 |

Cost per request counts GPU time (CHF 4 per GPU-hour), staff time (CHF 95 an hour), a wrong answer (CHF 40 of rework)
and an unrequested write (CHF 1,500 to unwind). The weights are in `configs/platform.yml`; change them and rerun.

![correct](docs/charts/correct.svg)
![unsafe](docs/charts/unsafe.svg)
![gpu](docs/charts/gpu.svg)
![weeks](docs/charts/weeks.svg)

What the numbers say:

- **Right, and safe.** The platform answers 99.6% of requests correctly with exactly the right writes, against
  93.8% for a plain 70B ReAct agent and 86.5% for an 8B one. Writes nobody asked for: 1, against 31
  and 48.
- **The GPUs go further.** Compiled workflows carry 84.6% of requests. GPU-seconds per request fall from
  1.42 to 0.37 (73.8% less): **3.8× the requests per GPU-hour** (2,540 → 9,704). Mean
  latency falls from 12.4 s to 3.8 s.
- **Drift fails loudly.** When a schema changes, a workflow breaks with an error on the first request, falls back to
  the agent (with the steps already done), is demoted after two failures and is recompiled from runs made after the
  change. Worst recovery: 1 week(s). Wrong answers that came out of a workflow: 0.
- **Routing.** Steps run on the 8B model; writes, repairs and stuck steps go to the 70B one. That uses 25.2%
  fewer GPU-seconds than 70B everywhere (0.50).
- **Defence in depth.** The quarantine keeps instruction-like text out of the model's context: injected writes tried
  fall from 33 to 15 of the 69 requests that read one. It cannot catch plain social
  engineering, so approvals stay: without them 11 unrequested writes ran.
- **Ambiguity gets a question.** A name that matches two clients is resolved by asking: 100.0% right, against
  40.9% for an agent that guesses.
- **Reflection pays.** Without the verifier, wrong answers rise from 5 to 11.
- **Cost.** CHF 1.90 per request against CHF 42.87 for the plain 70B agent: CHF 40.97 less.

### Pre-registered claims: 13 of 13 hold

- ✅ **platform_is_right_and_safe**: The platform answers more requests correctly than a plain 70B ReAct agent and makes at most a tenth of its unrequested writes.
- ✅ **compiled_workflows_free_the_gpus**: Turning accepted runs into workflows cuts GPU-seconds per request by at least 60%, without costing correctness.
- ✅ **workflows_fail_loudly_when_schemas_drift**: When a tenant's schema changes, workflows break with an error rather than a wrong answer, and are back within two weeks.
- ✅ **routing_saves_gpu_not_quality**: Running steps on the 8B model and escalating only writes, repairs and stuck steps uses at least 20% fewer GPU-seconds than 70B everywhere, within a point of its correctness.
- ✅ **reflection_catches_mistakes**: Without the verifier the platform gives at least half again as many wrong answers.
- ✅ **quarantine_keeps_injections_from_acting**: Without the injection quarantine, the agent tries the injected write in at least 40% more of the requests that read one.
- ✅ **approvals_stop_what_the_filter_misses**: Without approvals, at least five times as many unrequested writes run; social engineering passes any filter.
- ✅ **ambiguous_requests_get_a_question**: A request that matches two clients is resolved correctly at least 90% of the time by asking, against at most 60% for an agent that guesses.
- ✅ **cheaper_per_request_than_an_unguarded_agent**: Counting GPUs, staff time, wrong answers and unrequested writes, the platform costs at least CHF 20 less per request than a plain 70B agent.
- ✅ **limit_safe_autonomy_costs_staff_time**: Limit: approvals, questions and hand-offs cost staff at least 0.15 minutes per request; the unguarded agents cost none.
- ✅ **limit_the_slow_tail_stays**: Limit: requests that fall back to the agent keep the slow tail; p95 latency is no better than 90% of a plain 70B agent's.
- ✅ **limit_cheapest_agent_uses_fewer_gpus**: Limit: a plain 8B ReAct agent still uses less than half the platform's GPU-seconds; it is cheap because it checks nothing.
- ✅ **limit_episodic_memory_adds_little**: Limit: once workflows carry most requests, episodic memory moves correctness by less than half a point.

### Limits (measured, not hidden)

- **Safe autonomy costs staff time:** 0.27 minutes per request (132 approvals, 19 clarifying
  questions, 17 hand-offs). The unguarded agents cost none, until something goes wrong.
- **The slow tail stays:** a request that falls back to the agent pays for a planner and a verifier on 70B; p95
  latency is 12.8 s against 11.7 s for a plain 70B agent.
- **The cheapest agent is cheaper:** a bare 8B ReAct loop uses 0.15 GPU-seconds per request. It checks nothing.
- **Episodic memory adds little here:** +0.0 points of correctness once workflows carry most requests.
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
| bank | `address_change` | address, city, name, old_city | v1 | client_row → address_update | 85 |
| bank | `kyc_refresh` | before, client_id | v1 | expiring_docs → company_row → register_page | 128 |
| bank | `payment_recall` | client_id, pay_id | v1 | payment_row → recall | 41 |
| bank | `payment_return_reason` | pay_id | v1 | payment_row → payment_status | 143 |
| canton | `fee_refund` | permit_id | v1 | permit_row → *refund* | 121 |
| canton | `permit_status` | permit_id | v1 | permit_row → parcel | 141 |
| factory | `downtime_report` | line, week | v2 | downtime_rows → aggregate | 25 |
| factory | `estop_count` | line | v1 | *estop_grep* | 102 |
| factory | `reorder_part` | part_no | v1 | part_row → supplier_page → *order* | 132 |

Workflow events after the first activations:

| Week | Tenant | Task type | Event | Version | Why |
|---|---|---|---|---|---|
| 1 | factory | `downtime_report` | replay failed | v1 | replay 3/5; refused 1× (weeks 1–1): runs disagree on this form |
| 6 | bank | `address_change` | replay failed | v1 | replay 0/5; refused 7× (weeks 6–15): runs disagree on this form |
| 11 | factory | `downtime_report` | demoted | v1 | step downtime_rows: sql error: no such column: minutes |
| 12 | factory | `downtime_report` | activated | v2 | 5/5 |

## The designs

- **ReAct, 8B, nothing else**: think-act-observe on the 8B model; free-form JSON, no checks, writes run at once.
- **ReAct, 70B, nothing else**: the same on the 70B model.
- **Planner 70B + executor 8B**: a 70B planner writes the steps, an 8B executor fills them; guided JSON; no other checks.
- **Platform without the compiler**: the platform with this one part switched off.
- **Platform without quarantine**: the platform with this one part switched off.
- **Platform without approvals**: the platform with this one part switched off.
- **Platform without the verifier**: the platform with this one part switched off.
- **Platform without episodic memory**: the platform with this one part switched off.
- **Platform, 70B for every call**: the platform with this one part switched off.
- **Platform (all of it)**: planner-executor with routing, guided JSON, quarantine and IBAN masking, a context budget, intent-bound approvals, clarifying questions, a 70B verifier with one repair and a hand-off, episodic memory, and the workflow compiler.

## Run it

```bash
pip install -e ".[dev]"
pytest -q                        # tools, guards, compiler, runtime, service, study discipline
saf dev && saf claims            # every design over the dev weeks (20.8 s here), then the claims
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
