# GDR 0005: No names or typed text in facts

- Status: accepted
- Date: 2026-12-24

## Context

A fact is not erased to correct it, but a name sometimes has to be removed.

## Decision

A fact holds identifiers, amounts and dates. Names and typed text live only in rows that can be changed.

## Consequences

- A name can be removed without rewriting history.
- A dossier gets its retention category and period when it is created, and a closing date when it closes. After the period its content is destroyed and a record of that remains.
