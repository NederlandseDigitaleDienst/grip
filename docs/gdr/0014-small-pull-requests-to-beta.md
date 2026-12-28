# GDR 0014: Small pull requests to `beta`, reviewed by risk

- Status: accepted
- Date: 2026-12-27

## Context

Much of the code is written with AI. Reading everything is not possible, so attention has to go where a mistake is expensive.

## Decision

All changes reach `beta` through a pull request with one subject. Each pull request has a risk class that decides how it is reviewed. High-risk work is never mixed with other work. A `main` branch appears once a second person reviews the high-risk work and the review process is in place.

## Consequences

- Every pull request gets an independent review and is reviewed by a person, and passes the automated checks as soon as they exist.
- A test is never skipped or switched off to get a green build.
