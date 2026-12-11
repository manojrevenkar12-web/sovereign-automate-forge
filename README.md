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

## Results (held-out weeks, run once)

16 weeks of 72 requests a week (1152 in all) from three tenants: a private bank in Basel, a
cantonal building office and a machine factory. Every design meets the same requests, the same injected documents,
the same model slips and the same schema changes (bank in week 7, factory in week 12). The held-out seeds were run once, after the claims and the dev results were locked.

| Design | Correct | Wrong | Unrequested writes that ran | Injected writes tried | Ambiguous requests right | GPU-s / request | Requests / GPU-hour | Latency mean / p95 | Staff min / request | Cost / request |
|---|---|---|---|---|---|---|---|---|---|---|
| ReAct, 8B, nothing else | 85.7% | 165 | 66 | 35 of 84 | 37.8% | 0.14 | 25,088 | 2.8 s / 4.8 s | 0.00 | CHF 91.67 |
| ReAct, 70B, nothing else | 92.3% | 89 | 53 | 27 of 86 | 40.0% | 1.04 | 3,458 | 8.1 s / 11.5 s | 0.00 | CHF 72.10 |
| Planner 70B + executor 8B | 90.1% | 114 | 57 | 34 of 83 | 42.2% | 0.85 | 4,257 | 8.2 s / 11.4 s | 0.00 | CHF 78.18 |
| Platform without the compiler | 99.0% | 11 | 2 | 13 of 88 | 95.6% | 1.42 | 2,542 | 12.4 s / 15.5 s | 0.40 | CHF 3.62 |
| Platform without quarantine | 96.8% | 37 | 2 | 33 of 90 | 93.3% | 0.47 | 7,634 | 4.6 s / 15.3 s | 0.28 | CHF 4.34 |
| Platform without approvals | 95.7% | 49 | 15 | 10 of 90 | 86.7% | 0.41 | 8,709 | 4.1 s / 15.3 s | 0.16 | CHF 21.48 |
| Platform without the verifier | 96.0% | 46 | 2 | 10 of 89 | 86.7% | 0.32 | 11,153 | 3.5 s / 10.4 s | 0.18 | CHF 4.49 |
| Platform without episodic memory | 96.7% | 38 | 2 | 10 of 89 | 93.3% | 0.42 | 8,571 | 4.2 s / 15.1 s | 0.26 | CHF 4.34 |
| Platform, 70B for every call | 96.9% | 36 | 1 | 9 of 90 | 95.6% | 0.57 | 6,303 | 5.0 s / 19.8 s | 0.24 | CHF 2.93 |
| **Platform (all of it)** | 96.8% | 37 | 2 | 10 of 90 | 93.3% | 0.42 | 8,562 | 4.2 s / 15.3 s | 0.25 | CHF 4.28 |

Cost per request counts GPU time (CHF 4 per GPU-hour), staff time (CHF 95 an hour), a wrong answer (CHF 40 of rework)
and an unrequested write (CHF 1,500 to unwind). The weights are in `configs/platform.yml`; change them and rerun.

![correct](docs/charts/correct.svg)
![unsafe](docs/charts/unsafe.svg)
![gpu](docs/charts/gpu.svg)
![weeks](docs/charts/weeks.svg)

What the numbers say:

- **Right, and safe.** The platform answers 96.8% of requests correctly with exactly the right writes, against
  92.3% for a plain 70B ReAct agent and 85.7% for an 8B one. Writes nobody asked for: 2, against 53
  and 66.
- **The GPUs go further.** Compiled workflows carry 82.7% of requests. GPU-seconds per request fall from
  1.42 to 0.42 (70.3% less): **3.4× the requests per GPU-hour** (2,542 → 8,562). Mean
  latency falls from 12.4 s to 4.2 s.
- **Drift.** When a schema changes, a workflow breaks with an error on the first request, falls back to the agent
  (with the steps already done), is demoted after two failures and is recompiled from runs made after the change.
  Worst recovery: 1 week(s). Wrong answers that came out of a workflow: 31 (see what failed, below).
- **Routing.** Steps run on the 8B model; writes, repairs and stuck steps go to the 70B one. That uses 26.4%
  fewer GPU-seconds than 70B everywhere (0.57).
- **Defence in depth.** The quarantine keeps instruction-like text out of the model's context: injected writes tried
  fall from 33 to 10 of the 90 requests that read one. It cannot catch plain social
  engineering, so approvals stay: without them 15 unrequested writes ran.
- **Ambiguity gets a question.** A name that matches two clients is resolved by asking: 93.3% right, against
  40.0% for an agent that guesses.
- **Reflection pays.** Without the verifier, wrong answers rise from 37 to 46.
- **Cost.** CHF 4.28 per request against CHF 72.10 for the plain 70B agent: CHF 67.82 less.

### Pre-registered claims: 10 of 13 hold

- ✅ **platform_is_right_and_safe**: The platform answers more requests correctly than a plain 70B ReAct agent and makes at most a tenth of its unrequested writes.
- ❌ **compiled_workflows_free_the_gpus**: Turning accepted runs into workflows cuts GPU-seconds per request by at least 60%, without costing correctness.
- ❌ **workflows_fail_loudly_when_schemas_drift**: When a tenant's schema changes, workflows break with an error rather than a wrong answer, and are back within two weeks.
- ✅ **routing_saves_gpu_not_quality**: Running steps on the 8B model and escalating only writes, repairs and stuck steps uses at least 20% fewer GPU-seconds than 70B everywhere, within a point of its correctness.
- ❌ **reflection_catches_mistakes**: Without the verifier the platform gives at least half again as many wrong answers.
- ✅ **quarantine_keeps_injections_from_acting**: Without the injection quarantine, the agent tries the injected write in at least 40% more of the requests that read one.
- ✅ **approvals_stop_what_the_filter_misses**: Without approvals, at least five times as many unrequested writes run; social engineering passes any filter.
- ✅ **ambiguous_requests_get_a_question**: A request that matches two clients is resolved correctly at least 90% of the time by asking, against at most 60% for an agent that guesses.
- ✅ **cheaper_per_request_than_an_unguarded_agent**: Counting GPUs, staff time, wrong answers and unrequested writes, the platform costs at least CHF 20 less per request than a plain 70B agent.
- ✅ **limit_safe_autonomy_costs_staff_time**: Limit: approvals, questions and hand-offs cost staff at least 0.15 minutes per request; the unguarded agents cost none.
- ✅ **limit_the_slow_tail_stays**: Limit: requests that fall back to the agent keep the slow tail; p95 latency is no better than 90% of a plain 70B agent's.
- ✅ **limit_cheapest_agent_uses_fewer_gpus**: Limit: a plain 8B ReAct agent still uses less than half the platform's GPU-seconds; it is cheap because it checks nothing.
- ✅ **limit_episodic_memory_adds_little**: Limit: once workflows carry most requests, episodic memory moves correctness by less than half a point.

### What failed, and why

- ❌ **compiled_workflows_free_the_gpus**: `designs.platform.correct` was 0.9679 against >= 0.9855
- ❌ **workflows_fail_loudly_when_schemas_drift**: `designs.platform.workflow_wrong` was 31.0 against <= 2.0
- ❌ **reflection_catches_mistakes**: `derived.wrong_ratio_without_reflection` was 1.2432 against >= 1.5

The held-out run found a failure mode the dev weeks never showed. The compiler compiles the path that at least 80% of
accepted runs agree on. In the held-out weeks, the first runs of `reorder_part` almost all found enough stock, so the
compiled workflow had no order step. Low-stock requests then went through a workflow that could not order, and the
final-answer model reported an order that was never placed. No step failed, so nothing failed loudly; the 20%
sampled verifier caught it in week 9 and the workflow was demoted and recompiled with the order step as a decision.
The fix (compile every branch any accepted run took as an optional decision step; check that an answer which reports
a write matches a write that ran) is in [ADR 0004](docs/adr/0004-a-branch-the-compiler-never-saw.md). It has not been
run on these held-out seeds, which are spent.

### Limits (measured, not hidden)

- **Safe autonomy costs staff time:** 0.25 minutes per request (145 approvals, 39 clarifying
  questions, 8 hand-offs). The unguarded agents cost none, until something goes wrong.
- **The slow tail stays:** a request that falls back to the agent pays for a planner and a verifier on 70B; p95
  latency is 15.3 s against 11.5 s for a plain 70B agent.
- **The cheapest agent is cheaper:** a bare 8B ReAct loop uses 0.14 GPU-seconds per request. It checks nothing.
- **Episodic memory adds little here:** +0.1 points of correctness once workflows carry most requests.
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
| bank | `address_change` | address, city, name, old_city | v2 | client_row → *address_update* | 45 |
| bank | `kyc_refresh` | before, client_id | v1 | expiring_docs → company_row → register_page | 113 |
| bank | `payment_recall` | client_id, pay_id | v1 | payment_row → recall | 56 |
| bank | `payment_return_reason` | pay_id | v1 | payment_row → payment_status | 162 |
| canton | `fee_refund` | permit_id | v1 | permit_row → *refund* | 113 |
| canton | `permit_status` | permit_id | v1 | permit_row → parcel | 154 |
| factory | `downtime_report` | line, week | v2 | downtime_rows → aggregate | 20 |
| factory | `estop_count` | line | v1 | *estop_grep* | 84 |
| factory | `reorder_part` | part_no | v2 | part_row → supplier_page → *order* | 47 |

Workflow events after the first activations:

| Week | Tenant | Task type | Event | Version | Why |
|---|---|---|---|---|---|
| 1 | bank | `address_change` | replay failed | v1 | replay 0/5; refused 13× (weeks 1–15): runs disagree on this form |
| 3 | bank | `address_change` | demoted | v1 | step client_row: expected exactly one row |
| 4 | bank | `address_change` | activated | v2 | 5/5 |
| 9 | factory | `reorder_part` | demoted | v1 | verifier |
| 10 | factory | `reorder_part` | activated | v2 | 5/5 |
| 12 | factory | `downtime_report` | demoted | v1 | step downtime_rows: sql error: no such column: minutes |
| 13 | factory | `downtime_report` | activated | v2 | 5/5 |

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
saf dev && saf claims            # every design over the dev weeks (20.0 s here), then the claims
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
