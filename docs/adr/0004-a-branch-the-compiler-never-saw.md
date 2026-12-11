# 0004: A branch the compiler never saw (found by the held-out run)

## What happened

The held-out run (run once, after the claims were locked) failed three claims. `workflows_fail_loudly_when_schemas_drift`
failed because 31 wrong answers came out of compiled workflows. `reorder_part` alone had 31 wrong answers (75% correct), against at most 3 in any other task type; its version 1 ran from week 2 to week 9.

The compiler compiled the path that at least 80% of accepted runs shared. The first accepted `reorder_part` runs of the
held-out weeks almost all found enough stock, so version 1 had no order step at all. A low-stock request then ran the
workflow: the reads succeeded, no step failed, and the final-answer model, reading a part below its minimum, reported
an order that no step had placed. The verifier samples 20% of workflow answers; it caught the mismatch in week 9 and
the workflow was demoted and recompiled with the order step as a decision. The two other failed claims follow from
this: correctness fell 2 points below the platform without the compiler, and reflection's share of fixes fell
because most errors now sat in unverified workflow answers.

## Decision (not yet run on held-out seeds)

1. Compile every branch that any accepted run took. Steps outside the majority path become optional decision steps;
   the share threshold applies only to runs that genuinely disagree (different steps, not fewer).
2. Add an effect check to every workflow answer: if the answer reports a write, a write of that kind must have run in
   this request; otherwise the workflow fails and the agent takes over.
3. Verify every workflow answer for the first N runs after an activation, then sample.

## Consequences

The held-out seeds are spent; these changes will be judged on new seeds with new pre-registered claims. The result
stands as reported in the README.
