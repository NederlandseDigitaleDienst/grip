# GDR 0024: One client talks to RegelHet, in the name of the person who acts

- Status: accepted
- Date: 2026-12-27

## Context

RegelHet, the server from RegelRecht that runs our regulations, believes whatever Grip says about who acts, what day it is and whether a fact was sent before (GDR 0017). A mistake there ends up in facts, and a fact is never erased.

## Decision

Only `grip.regelhet` talks to RegelHet.

- Every person has a session of their own in RegelHet, with the identifier of the person as the account. RegelHet keeps that account beside the fact. The client writes the same identifier in the fact itself, as `vastgelegd_door`, whatever the caller gives.
- What no person does goes in the name of Grip itself: setting the clock, asking for the overview and recording a role that Grip gave (GDR 0028).
- Before every write and every read the client looks at the clock of RegelHet. When it is behind, the client sets it to today in the Netherlands. It never sets the clock back, because RegelHet refuses a fact that is dated before the last one. A clock that is more than one day ahead stops every write and read.
- Every write has a key. The same fact with the same key is recorded once.
- One server records one fact at a time. When something else writes to RegelHet too, RegelHet answers 409, and the client sends the fact again with the same key.
- An amount goes to RegelHet and comes back as it is. An answer with an unknown value or a number with a fraction is an error, and never becomes zero or a rounded amount.

A test looks for sums in the code of the server and refuses what it finds. It is a tripwire: it knows the usual ways to calculate or round, and not every way there is. Another test refuses a column that could hold an amount.

## Consequences

- The sessions of RegelHet carry no rights of Grip. Every person gets the highest role there, because RegelHet asks for it to record facts of BZK. Whether someone may record or read is decided before the client is called (GDR 0023).
- The overview holds everything. It goes to nobody without the function that leaves out what a role may not read.
- When RegelHet gives no answer, nobody knows whether the fact was recorded. Sending it again with the same key is always safe, so the key has to come from whoever sends it again.
- Whoever needs a sum adds it to a regulation. A sum that is not about an amount, such as when a session ends, is listed in the test.
- Two servers on one RegelHet also work, but then a write waits longer, and with many of them a write can fail as busy.
- Around midnight two servers can disagree on the day. RegelHet then follows the one that is ahead, so a fact can get the date of the next day. Looking at the clock and setting it are two requests. Only when nobody asked anything all day, and two servers do so exactly at midnight, can one of them still set the clock back. The next request of the server that is ahead sets it right.
- When the clock of RegelHet is too far ahead, a person has to find out why. Without facts on a later day the clock can be set back by hand.
