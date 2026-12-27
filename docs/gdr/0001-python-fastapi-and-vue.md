# GDR 0001: Python with FastAPI on the server, Vue 3 for the screens

- Status: accepted
- Date: 2026-12-24

## Context

Grip needs a server, screens and a database that a small team can build and maintain. Sibling projects in government use several languages on the server, so there is no single house style to follow.

## Decision

The server is Python with FastAPI and PostgreSQL, managed with uv and just. The screens are Vue 3 with TypeScript, built with the web components of `@nldd/design-system`.

## Consequences

- The boundaries stay language neutral: the API in OpenAPI, the facts in PostgreSQL, the rules as regulations for RegelRecht.
- Moving to another server language later means rebuilding the server, not the screens or the database.
- Custom CSS is only used where the design system has no component.
