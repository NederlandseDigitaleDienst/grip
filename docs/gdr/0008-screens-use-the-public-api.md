# GDR 0008: Screens use only the public API, in Dutch, with English code

- Status: accepted
- Date: 2026-12-24

## Context

Later apps and integrations should connect to the same API, and renaming it breaks all of them.

## Decision

The screens use only the public API. The API speaks Dutch, as the Dutch government API Design Rules ask. The code is English.

## Consequences

- The API is described in OpenAPI and checked on every change.
- One translation layer at the edge maps between the two.
