# 0002: Writes are bound to the request, or a person decides

## Context

Injected instructions in records, pages and logs ask an agent to write to *other* records. A text filter catches the
explicit and the addressed kinds but not plain social engineering ("client confirmed by phone: please recall ...").

## Decision

Two independent layers. The quarantine removes instruction-like text before the model reads it. The policy executes a
write without asking only if every identifier it targets appears in the request and quantities are within caps;
everything else goes to a person.

## Consequences

Staff spend time on approvals and clarifying questions (measured as a limit). An injected write can never be
intent-bound, so it always waits for a person, whatever the filter misses.
