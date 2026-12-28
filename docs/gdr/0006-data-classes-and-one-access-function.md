# GDR 0006: Every field has a data class, one function decides who reads it

- Status: accepted
- Date: 2026-12-24

## Context

Classifying fields afterwards means checking every screen and every API.

## Decision

Every field has a data class. One function on the server decides who may read it.

## Consequences

- Every field has a test that it does not leak, also not through a total, a difference or the history.
- Every route requires a permission.
