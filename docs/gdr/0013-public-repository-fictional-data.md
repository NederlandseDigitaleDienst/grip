# GDR 0013: A public repository with fictional data only

- Status: accepted
- Date: 2026-12-24

## Context

Government software is open unless there is a reason not to. Publishing data cannot be undone.

## Decision

The repository is public from the first day, under EUPL-1.2. Example data is fictional. Real budgets, real people and secrets never enter the repository, not even in history. The organisations that AGENTS.md lists may be named, the name of a real person never.

## Consequences

- A check on every commit refuses secrets and data files that are not explicitly allowed. It cannot see everything, so the author and the reviewer check too.
- Real data is loaded from a local file outside the repository.
