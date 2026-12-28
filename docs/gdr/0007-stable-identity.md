# GDR 0007: A person and an organisation have a stable identity

- Status: accepted
- Date: 2026-12-24

## Context

Without it, Grip cannot recognise the same person in several instances.

## Decision

A person and an organisation have an identity of their own, separate from name, email address and the way of signing in. The citizen service number is never used.

## Consequences

- Sign-in methods are linked to one person, so a new method changes nothing else.
- An organisation keeps every external identifier it has, such as TOOI or a chamber of commerce number.
