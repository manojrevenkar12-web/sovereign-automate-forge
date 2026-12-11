# AGENTS.md

How to work in this repository, for people and coding agents alike.

## Fast feedback

```bash
pip install -e ".[dev]"
ruff check src tests && pytest -q      # seconds
saf dev && saf claims                  # the dev weeks, all designs (~25 s)
saf readme && saf export               # README, charts, dashboard data
cd dashboard && npm ci && npm test && npm run build
```

## Invariants

1. **The runtime never sees the truth.** `saf.agent`, `saf.tools` and `saf.automate` must not import `saf.world.tasks`,
   `saf.world.oracle` or `saf.sim`. Only `saf.sim` and `saf.study` may. The simulated models are the only place that
   reads a task's needs.
2. **Data is not instructions.** Tool results reach a model only through `Runtime.execute`, which applies the
   quarantine and IBAN masking. Never put raw tool output into a prompt anywhere else.
3. **Every write goes through the policy.** A tool call with a side effect is decided by `policy.decide`; a person
   decides what it cannot bind to the request. No code path executes a write without that check.
4. **Workflows are learned, replayed, then activated.** Nothing writes a workflow by hand. A workflow is activated only
   after it reproduces the answers of the runs it was learned from; it is demoted after repeated failures.
5. **Same luck for every design.** Every random draw is keyed (`saf.lib.keyed`) on seed, request and purpose; never on
   call order. A design change changes outcomes, never the dice.
6. **Settings live in config.** Model profiles and the world in `configs/world.yml`; designs, prices, the compiler and
   the policy caps in `configs/platform.yml`. No magic numbers in code.
7. **Generated files are generated.** `README.md`, `docs/charts/*` and `dashboard/public/data/results.json` come from
   `saf readme` and `saf export`. Edit `docs/README.template.md` instead.
8. **Held-out runs once.** `saf lock` hashes the claims and the dev results; `saf heldout` refuses if either changed
   and refuses to run twice. A failed claim is reported, never rewritten. Log the run in `docs/HELDOUT_LOG.md`.

## Conventions

- Python 3.11+, numpy and PyYAML in the core; FastAPI only in `saf.serve`.
- A tool never raises into the agent loop: it returns `ToolResult(ok=False, error=...)` the agent can read.
- Commit messages say what changed and why, in plain words.
