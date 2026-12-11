# Held-out log

Each line is one run of `saf heldout`. There should be exactly one.

| Date | Commit locked | Claims hash | Dev hash | Result |
|---|---|---|---|---|
| 2026-12-11 | b916ecb | 2929c5b93b0e222e | 21366c31e6cd7121 | 10 of 13 claims hold. Failed: compiled_workflows_free_the_gpus (correctness check), workflows_fail_loudly_when_schemas_drift (31 wrong workflow answers, reorder_part v1 had no order branch), reflection_catches_mistakes (1.24 < 1.5). See ADR 0004. |
