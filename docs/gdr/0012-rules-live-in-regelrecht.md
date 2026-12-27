# GDR 0012: Rules, flow and sums live in RegelRecht

- Status: accepted
- Date: 2026-12-24

## Context

A choice that lives in application code cannot be traced back to a rule. A trial with fictional data showed that the core of RegelRecht can run a grant, an assignment and an expense, and can add up the amounts. Real sign-in, many users at once and calculating with rates were not tested.

## Decision

Rules, facts, flow and sums come from the core of RegelRecht. Python is a thin shell: signing in, who sees which field, imports, shared editing and the API for the screens. This holds for now. We weigh it again after the first step and record the outcome in a new GDR.

## Consequences

- Grip pins one version of RegelRecht and reruns all worked examples on every new version.
- A test will guard that the shell stores and recalculates no amounts.
- What is missing is offered to RegelRecht, after a maintainer agrees.
- Some regulations come from a repository that is not public yet. Without access, that part of Grip cannot be run.
