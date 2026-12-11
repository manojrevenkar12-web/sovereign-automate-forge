# SKILLS.md

Repeatable tasks, step by step.

## Add a tool

1. Write the function in `saf/tools/builtin.py`: `fn(env, args) -> ToolResult`, never raising.
2. Register it in `toolbox()` with a JSON schema and a `side_effect(args)` predicate. Anything that changes state is a
   side effect.
3. Add tests for the happy path and for every way it refuses (tests/test_tools_guards.py).
4. Rerun `saf dev && saf claims`; a new tool changes every prompt's length and so the GPU numbers.

## Change a prompt or a model

1. Bump `PROMPT_VERSION` in `saf/agent/llm.py` (every trace records it).
2. For a model, edit its profile in `configs/world.yml` (study) or `SAF_MODEL_SMALL` / `SAF_MODEL_LARGE` (service).
3. Run `saf dev && saf claims` and compare with the committed `results/dev.json` before merging.

## Onboard a task type

1. Nothing to code for the runtime: the agent handles it; the compiler learns a workflow once enough accepted runs
   agree (`configs/platform.yml` → `compiler`).
2. Watch `GET /v1/workflows` and the workflow log: "refused" means the runs disagree on that form shape (often an
   ambiguous request that needs a person every time). That is the system working.
3. For the study, add a `Family` in `saf/world/tasks.py` with its needs, facts and generator; the oracle and the
   simulated models pick it up.

## Respond to a demoted workflow

1. Read the demotion reason in the workflow log (template, tool error, empty result, verifier).
2. If a schema or API changed, do nothing: the compiler waits for runs made after the change and recompiles.
3. If runs keep disagreeing, look at the traces of the fallbacks; a new branch in the business process usually
   needs a form field.

## Run the held-out weeks (once)

1. `saf claims` must show every claim holding on dev. `saf lock`.
2. Commit the lock. `saf heldout`. Commit the results whatever they say, add a line to `docs/HELDOUT_LOG.md`.
3. `saf readme && saf export`, screenshot the dashboard, commit.
