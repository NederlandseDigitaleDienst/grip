# GDR 0015: What counts against the budget

- Status: accepted
- Date: 2026-12-27

## Context

A team has to see costs coming before there is an invoice, and every screen and rule has to count them the same way.

## Decision

The budget as a whole is the limit, and it is the sum of one or more grants. Budget lines are the plan. A claim may be linked to a line but does not have to be.

Available is the budget minus what is claimed minus what is expected. An amount is claimed from a recorded promise, an assignment letter or a quote.

## Consequences

- Grip keeps two dates: that of the promise, and that on which the agreement was verifiably recorded. The second decides the budget year.
- An expense above what is available is not refused. Grip reports the shortfall, the person who decides gives a reason, and both are recorded.
- Every claim names its requester, contractor and budget holder.
