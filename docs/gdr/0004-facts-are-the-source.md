# GDR 0004: Every action is a recorded fact

- Status: accepted
- Date: 2026-12-24

## Context

History that was never recorded cannot be recovered.

## Decision

Every action that changes the administration is recorded as a fact: who determined what, in which role, on behalf of which organisation, and when. That covers amounts, and also decisions, mandates, roles and access, permission to share and changes in the organisation. State is derived from facts and is never set by hand.

## Consequences

- Correcting is a new fact. Repairing a typo and recording a changed amount are different kinds of fact.
- An export of all facts can be loaded into an empty instance and yields the same state, without the names and typed texts.
- Names and typed text are not part of a fact (GDR 0005), and typing together in a long text is not an action in this sense (GDR 0010).
- Role grants do not meet this yet: Grip keeps them as dated rows that name who granted them.
