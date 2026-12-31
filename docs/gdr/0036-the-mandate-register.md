# GDR 0036: A mandate belongs to a function, and both are facts of the instance

- Status: accepted
- Date: 2026-12-31

## Context

A decision names the mandate it relies on, and a mandate belongs to a function and not to a person (GDR 0011). Grip starts with a small register of its own, because the mandate regulations themselves are not in RegelRecht yet. Later on a decision has to show what was allowed on the day it was taken, also when the mandate has ended or changed since.

## Decision

The regulation `mandaatregister` holds the register as facts of the instance, recorded by an administrator:

| Fact | Refers to | What it holds |
| --- | --- | --- |
| `1#MANDAAT` | nothing | An identifier of its own, the function, the organisation that gave the mandate, the maximum, whether someone may decide on an own request, and the first day |
| `2#FUNCTIEVERVULLING` | nothing | An identifier of its own, the function, the person and the first day |
| `3#BEEINDIGING` | one of the two | The last day |
| `4#INTREKKING` | one of the three | Nothing more: it was recorded in error |

- A maximum is an amount for one decision. Without a maximum there is no limit. The amount of the maximum itself is still allowed.
- A mandate and a function hold from the first day up to and including the last. Without a last day they hold until further notice. Both days can be in the past or the future, from 2000 up to and including 2100.
- Nobody may decide on an own request, unless the mandate says so. That is a property of the mandate, because it comes from the document that gives it.
- There is no change and no correction. Another maximum is a new mandate with a first day of its own, and the old one ends. So a mandate that ended keeps showing what a decision relied on.
- An end counts once. Another last day takes a withdrawal of the end, and then a new end.
- A withdrawal takes a mandate, or a function that someone holds, out of the register, also when a decision relies on it. The regulation does not guard that. The API refuses the withdrawal as long as such a decision counts. Ending it is the way.
- An identifier is used once, also after a withdrawal. The function is the identifier of a text, so no fact holds a name (GDR 0005).

The answer `mandaatregister` gives every mandate and every function that someone holds or held, with the last day and whether it holds today. What was withdrawn is not in it. RegelHet works out whether something holds, on the day of its clock.

Only a `beheerder` reads and records the register in the API, with a permission of its own. Keeping it also takes the permission to record texts, for the names and the sources, and the list of people. Only a `beheerder` has all of these. The name of a function is a text of the kind `functie`, which is recorded first. The identifier of a mandate, and of someone in a function, is the key of the request that recorded it. The answer has the names beside the identifiers. A maximum has the class `financieel` and every other field `basis` (GDR 0023).

## Consequences

- A person can hold several functions, a function can have several mandates, and several people can hold one function. RegelHet refuses none of that, also not the same thing twice with another identifier.
- A mandate for a function that nobody holds, and a function without a mandate, are accepted. They allow nothing.
- RegelHet does not know whether a function, a person or an organisation exists. The API checks that.
- An end can be recorded for a day that has passed. What was decided in between stays as it is. Only a new decision looks at the register.
- RegelHet keeps a row for every mandate, every function that someone holds and every withdrawal in the register. The limit of GDR 0027 holds for each of these kinds. An end changes a row and has no limit.
- The budget does not change by any of this.
- Withdrawing an end names the last day that the user saw. When the end that counts has another day by then, the API refuses it, so nobody withdraws an end that was not on the screen.
- The history of a year holds nothing of the register, because it is not about a year. The facts say who recorded something and when, and the API does not show that yet.
