# GDR 0003: Every piece of data has one owner, elsewhere a reference

- Status: accepted
- Date: 2026-12-24

## Context

Copies drift apart and have to be cleaned up everywhere.

## Decision

The instance that records a piece of data, such as the amount of a quote, owns it, and only that instance changes it. Others keep a reference and read it live.

## Consequences

- A decision that relies on a value from another instance records that value, its source and the moment it was read.
- A total that depends on an unreachable source is shown as incomplete.
- Grip does not store combined totals of several sources.
