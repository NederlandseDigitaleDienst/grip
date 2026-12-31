# GDR 0027: How a request becomes a fact

- Status: accepted
- Date: 2026-12-28

## Context

A fact is never erased (GDR 0004), and RegelHet accepts more than it should. It knows no people, organisations or texts, and it sees no difference between an identifier and a name that someone typed. So the server checks a request before anything is recorded.

## Decision

Only a `beheerder` records and asks what a new claim would do. One permission covers all of it, except the mandate register, which has one of its own (GDR 0036), and asking for an expense and deciding on it, which other roles do too (GDR 0037). The server fills in who recorded it, in which role and on behalf of which organisation. A grant is recorded on behalf of the granter, who has no instance of its own (GDR 0034).

A fact holds identifiers and no text (GDR 0005):

- Every claim, budget line, grant, activity, reason and source is a text with a kind. It is recorded first, and its identifier goes into the fact. A person and an organisation have to exist.
- So an identifier is always a UUID that Grip made or checked. A name, a text or an identifier with a slash cannot end up in a fact.
- An addendum has no text. Its identifier is the key of the request.
- What a change, a correction, a withdrawal or an addendum refers to is an identifier from the history, and belongs to the claim or budget line in the address.

Every write has a key that the sender makes, in `Idempotency-Key`. The same request with the same key gets its first answer again, also when something changed since, such as a claim that was withdrawn. Another fact with that key is refused, and so is another text.

The server refuses what the regulation cannot see:

- a withdrawal that changes nothing: of what was withdrawn already, or of what hung under it. A correction of a withdrawn change of a claim still counts, so that one can be withdrawn
- anything that is added to what was withdrawn
- a claim on a budget line that is not in its year
- a grant that ends before its first year
- a new budget line with an amount in a year of which the planning was changed already. It starts at zero and gets its amount with a change. Nothing records that a plan was submitted, and a change is the first sign of it. A correction gives such a line no submitted amount either
- a change or a correction that takes a budget line out of a year in which a claim is on it. The year can stay with an amount of zero
- a text without anything to see, and one with characters that turn the direction of the text, because it reads differently from what it holds
- a new fact when there are 900 of its kind, if RegelHet keeps a row for each fact of that kind. It goes through a thousand rows at most

RegelHet keeps a row for every claim, promise, quote, accepted quote, letter, addendum, reason, set of payment periods, budget line, change of the amounts of a line, and withdrawal. The other changes and all corrections only change a row, so they have no limit and what is full can still be corrected.

The rest is up to the regulation. The server turns the name of the check that failed into a Dutch sentence. It never passes on the text of RegelHet, which can hold amounts. When a write fails, the answer says whether something was recorded, or that nobody knows and the same request can be sent again.

## Consequences

- These are accepted, because no check can tell that they are wrong: a second claim or grant for the same promise, a basis that is weaker than the one that counts (GDR 0018), and payment periods that overlap or do not add up to the claim (GDR 0020). Adding them up in the server would be a sum. The forecast shows the difference.
- A grant can only be recorded. RegelHet gives the facts of the granter to nobody, so the server cannot see what a change, a correction or a withdrawal of a grant refers to, and cannot count the grants against the limit. It needs a way to read them first.
- Withdrawing stops at 900 as well, because after a thousand withdrawals RegelHet refuses every new claim and budget line.
- The limit guards the thousand rows and not the memory of RegelHet. One year with 100 claims can take 1.3 GB, depending on what is recorded with them, and this grows with the square of the claims. So a RegelHet with 2 GB stops long before 900 claims.
- A key is kept where the thing itself is kept: that of a text in the database, that of a fact in RegelHet. So one key can record a text and then a fact. That does no harm, because each of them is still recorded once.
- An addendum that is sent twice with two keys counts twice. The key is its identifier, and nothing else tells the two apart. Anything else that is sent twice is refused or changes no amount. So a screen makes one key for each form that is filled in, and not one for each click.
- A budget line can be withdrawn while a claim is on it, and so can the change that brought it into the year of that claim. The claim then counts as one without a line.
- Between the check and the recording something can change. Two people who record at the same moment can still withdraw one thing twice. That changes no amount.
- A text that was recorded and never used stays.
- Another role that records gets the permission in `grip.access`. It then sees the reasons of a refusal, and they tell something about what was recorded.
- A new contractor has no route yet. Until then only the organisations that are in the database can be one.
- Withdrawing a correction that brought a line into the year of a claim is accepted, like withdrawing the line or the change itself.
- When the first change of a planning is withdrawn while a later one stands, a line added in between can get a submitted amount through a correction.
