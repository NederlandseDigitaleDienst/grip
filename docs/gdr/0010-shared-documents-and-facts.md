# GDR 0010: Long texts are written together, amounts and decisions change by fact

- Status: accepted
- Date: 2026-12-24

## Context

Turning a column into a shared document later touches storage, API and screens.

## Decision

Long texts are edited together in one shared document (Yjs). Amounts and decisions change only through a fact recorded by one person.

## Consequences

- Finalising a document freezes its text.
- Recording an amount or a decision requires a connection, so the server can check it.
