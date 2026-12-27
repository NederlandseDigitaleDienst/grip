# GDR 0009: Amounts in whole cents, derived amounts calculated in one place

- Status: accepted
- Date: 2026-12-24

## Context

A stored total that differs from its parts cannot be trusted.

## Decision

Amounts are whole cents. Derived amounts are calculated in one place and are never stored as the current state. A decision or a year-end closing does record the figure it was based on, as evidence.

## Consequences

- Every amount on a screen can be traced back to its claims.
- Every calculation rule has a worked example as a test.
- Whole cents avoid the rounding differences of decimal numbers.
- With one place that calculates, every screen and export shows the same amount.
- With no derived amount stored, a total cannot be out of date.
- The price is that amounts are calculated again each time, so speed and memory need attention.
