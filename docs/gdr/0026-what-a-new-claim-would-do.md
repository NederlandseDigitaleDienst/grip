# GDR 0026: What a new claim would do is computed by RegelHet

- Status: accepted
- Date: 2026-12-28

## Context

Before someone records a claim, Grip shows what is left of the budget after it and whether a shortfall needs a reason (GDR 0015). That is a sum and a rule, so it does not belong in the server (GDR 0012). RegelHet can preview a decision, but not a fact.

## Decision

An article of `budget` answers the question for the budget year, the kind, the estimate and the assignment that a claim is paid from. The server asks it the way it asks for the overview, and nothing is recorded.

- The answer is what is available and the shortfall as if the claim were recorded, and whether the claim counts.
- A reason is needed when the claim counts for an amount, there is a shortfall then, and no recorded reason covers one of that size. RegelHet accepts a reason for a claim that counts and for no other.
- The answer says whether the estimate and the payment would be refused. What the regulation checks further, it checks when the claim is recorded.

Every amount in the answer has the class `herleidbaar`. Someone who sees only totals could otherwise ask with an estimate of zero, and read what GDR 0023 leaves out.

## Consequences

- A preview holds for the moment it was asked. Someone else can record a claim in between.
- It is about a new claim. What a letter, an addendum or a change would do has no preview yet.
- A rule about how a claim counts now stands in two places: `claim_op_budget` for what is recorded and this article for what is not. The worked examples of the preview record every claim after looking at it, and compare the two.
