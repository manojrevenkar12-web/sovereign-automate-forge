# 0003: Plan and verify on the 70B model, execute on the 8B one

## Context

A small open-weight model drifts over a long ReAct loop; a large one costs several times the GPU-seconds per token.

## Decision

The 70B model plans and verifies; the 8B model fills one planned step at a time. Writes, repairs and steps that failed
twice escalate to 70B. Guided JSON decoding removes malformed replies.

## Consequences

Fewer GPU-seconds than 70B everywhere at nearly the same correctness. Requests that fall back to the agent pay for a
planner and a verifier on 70B, which keeps the latency tail.
