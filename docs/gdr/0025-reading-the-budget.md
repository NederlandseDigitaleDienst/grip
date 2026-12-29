# GDR 0025: How the budget and its history are read

- Status: accepted
- Date: 2026-12-27

## Context

The screens and later apps read through one API (GDR 0008). RegelHet gives the overview of a year and the facts of the instance as they were recorded. It has no question for one claim, and it gives nobody the facts of the granter.

## Decision

- Every amount in an answer comes from RegelHet as it was. A field that a role may not read is left out of the answer, not set to null. An amount that is there is always the whole amount.
- `beheerder`, `team` and `meelezer` read the history. `team_totalen` does not: what was recorded, next to the totals of today, shows what one claim changed (GDR 0019).
- The history of a year holds every fact about each claim and budget line that any fact ever put in that year. It gives identifiers and what was entered, and nothing that was computed.
- A claim is asked for by its identifier alone. The server looks in the facts for the years that a fact put it in, and the overview of RegelHet says in which of those it counts now.

## Consequences

- The history has no grants. It needs a route in RegelHet that gives the facts of the granter to the executor, or a question about them in a regulation.
- A request for one claim reads all facts and then an overview. A question per claim in a regulation would make this one call.
- A fact with a field that the server does not know gives no history at all, so a new field gets a data class first.
