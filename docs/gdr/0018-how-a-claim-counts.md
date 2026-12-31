# GDR 0018: How a claim counts

- Status: accepted
- Date: 2026-12-27

## Context

GDR 0015 says that available is the budget minus what is claimed and expected. It does not say which amount counts when a claim has a promise, a quote and a letter, or how a shortfall gets its reason.

## Decision

A claim is a fact about one budget year. What happens to it later are facts of their own that refer to it: a basis, an addendum, a change, a correction or a withdrawal.

The strongest basis decides the amount, in whatever order they were recorded. From weak to strong: the estimate, a quote issued, the approval of a request ([GDR 0037](0037-a-request-is-a-claim-that-someone-decides-on.md)), a promise, a quote accepted, an assignment letter. The estimate and a quote issued are expected. The others are claimed. This narrows GDR 0015, which says that a quote is claimed: only an accepted quote is.

The year that the claim names decides where it counts. This supersedes the consequence of GDR 0015 that the date of the verifiable record decides the budget year. Both dates are still kept.

A letter names the whole amount of its claim, with what was agreed before. An addendum holds the difference with the one accepted quote or letter it refers to, and counts only as long as that one decides.

An expense paid from an assignment of the same year counts zero, as long as that assignment holds.

An identifier is used once. That of a withdrawn claim or addendum stays taken, so nothing that belonged to it can come back or move to another.

## Consequences

- An assignment over two years is two claims, one per budget year. The letter is recorded with both, each time with the part for that year. The whole amount of a letter is therefore the whole amount for one claim.
- An agreement that was recorded before its budget year is normal, such as a contract for next year. One that was recorded after its budget year is reported and still counts. A person decides whether the claim names the wrong year.
- When the letter is withdrawn, the promise counts again. A new letter starts without the addenda of the withdrawn one.
- A mistake in a claim is corrected. Only what a correction cannot change needs a withdrawal and a new claim with a new identifier.
- An expense counts for itself again once its assignment is withdrawn or moves to another year. RegelHet then shows it as counting.
- When the expenses paid from an assignment exceed it, RegelHet reports the excess with that assignment. What counts stays the same, so someone has to raise the assignment or let an expense count for itself.
- A claim never counts for less than zero.
- The reason for a shortfall is a separate fact about a claim that counts in that year. RegelHet adds the shortfall and the amount of the claim at that moment. The reason covers a shortfall up to that amount, less whatever its claim counts less since then. It lapses when its claim is withdrawn or leaves the year. RegelHet reports a missing reason and does not enforce one.
- A reason does not lapse when another claim is lowered or withdrawn. It can then cover a later shortfall of the same size.
- RegelHet reads at most 1000 claims, over all years together, and a withdrawn one keeps its place. One more and it answers nothing for any year. The same limit holds for every other kind of fact. Facts cannot be removed, so there is no repair from within. This has to be solved before the number comes near.
