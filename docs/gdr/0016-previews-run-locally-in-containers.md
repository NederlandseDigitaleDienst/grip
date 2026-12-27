# GDR 0016: Previews run locally in containers

- Status: proposed
- Date: 2026-12-27

## Context

Every pull request should be viewable before it is merged. The repository is public, so a pull request can contain code from anyone.

## Decision

A developer starts a preview on their own machine. It runs in containers without a way out and is reachable on that machine, and over their tailnet if they have one. There is no self-hosted runner.

## Consequences

- A fork is only built after a person has read the commit.
- The proxy removes all cookies. When Grip gets a sign-in cookie, the proxy has to keep exactly that one.
- A preview exists only while that machine is on.
