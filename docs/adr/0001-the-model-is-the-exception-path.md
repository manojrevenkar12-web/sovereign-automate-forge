# 0001: The model is the exception path

## Context

On a sovereign platform the GPUs are the scarce resource, and open-weight models slip more often than frontier
models over long tool-using runs. Most requests a business sends are the same few kinds, done the same way.

## Decision

Run new kinds of requests through an agent; record accepted runs; compile a kind into a workflow once enough runs
agree, and keep the model only where a decision is genuinely needed. Replay before activation; demote on repeated
failure; fall back to the agent with the steps already done.

## Consequences

GPU-seconds per request fall by most of the agent's cost and latency falls with them. Workflows can be wrong in a way
the agent would not (a stale template), so templates must fail loudly: an argument that cannot be rendered, a tool
error or an empty result where training never saw one ends the workflow. A slot is only trusted as a binding once it
has varied across runs.
