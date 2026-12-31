# GDR 0037: A request is a claim that someone with a mandate decides on

- Status: accepted
- Date: 2026-12-31

## Context

A team member asks for an expense, and someone who may decide approves or rejects it. A decision names its mandate and the figures it was based on (GDR 0011). The mandates are in a register of the instance (GDR 0036). The budget has to show a request before it is decided, because the money may be needed.

## Decision

A request is a claim of the kind `uitgave`, with a fact that says it was asked for. It is expected with its estimate, like any other claim without a basis. What happens to it are facts of `claim_op_budget` that refer to the claim itself, never to a change or a correction of it:

| Fact | What it holds | When it is refused |
| --- | --- | --- |
| `24#AANVRAAG` | The explanation, and the one person who benefits, if there is one | The claim is claimed already, or has a request |
| `25#TOEWIJZING` | Who has to decide | There is nothing left to decide, or this person may not decide |
| `26#GOEDKEURING` | The mandate, the amount and a reason, if there is one | As above, or someone else was assigned, the amount is not the estimate, or a reason is missing |
| `27#AFWIJZING` | The mandate and the reason | As with an approval, apart from the amount, or the claim has a promise, a quote accepted or a letter |

Someone may decide on a request with a mandate that holds today, for a function that this person holds today, up to and including its maximum. Three people may not:

- Who benefits, whatever the mandate says.
- Who asks for it, unless that mandate allows deciding on an own request. That is who the claim names now, and who it named when the request was recorded. So a later change of the claim takes nobody off this list.
- Who recorded it, with the same exception.

RegelHet checks this when the request is assigned and again when it is decided. Nobody decides without an assignment. The assignment that was recorded last counts.

An approval is a basis of its own. It weighs more than an estimate and a quote issued, and less than a promise, a quote accepted and a letter. So the amount is claimed from then on, and a later promise, accepted quote or letter replaces it. This adds to the order of GDR 0018. An approval below a quote that was issued lowers what counts, because it weighs more than that quote.

While a request waits for a decision, its claim gets no promise, accepted quote or letter. First decide, or withdraw the request. Only an approval that was withdrawn later leaves a request that waits next to one of those. Then it can be approved again, or the request withdrawn, but a rejection is refused: it would take away what was promised already.

The amount of an approval equals the estimate at that moment. So nobody approves an amount that changed after they looked at it.

An approval that leaves the year with a shortfall needs a reason. It is then the reason for that shortfall as well, with the rules of GDR 0018. What counts is the shortfall after the approval, so with the approved amount in the place of the estimate or the quote. One that is paid from an assignment of the same year counts for nothing and needs no reason.

RegelHet adds to a decision what was available, the maximum of the mandate and whether it was about an own request. With an approval that is what is left after it, and with a rejection what there was before it. So a decision still shows what it was based on when the register or the budget has changed.

A rejection takes the claim away, like a withdrawal. It cannot be withdrawn itself. RegelHet keeps in the rejection what the list of requests shows of it.

The answer `aanvragen` gives the requests of every year that count or were rejected, with who may decide on each of them today.

The contractor and the budget holder of a claim may be null, because who asks does not always know them. A change or a correction may send null for one of them only while the claim has none now. So one that is known does not get lost by accident.

### Who reads it in the history

These fields are new in the history, with a class of GDR 0023:

| Field | Class | Why |
| --- | --- | --- |
| `ten_gunste_van` | `inzet` | It is about a person, such as who follows a training. Without this class the field is missing, also when it is null, because that there is nobody says something too |
| `beslisser`, `mandaat` | `basis` | They say who decided and on what ground, like who recorded a fact. They hold an identifier and no name |
| `toelichting_bij_aanvraag` | `basis` | It is an identifier. The text itself can say who the expense is for, so an answer that gives the text has to choose a class for it |

The amount of an approval is a `bedrag` and its reason a `reden`, with the classes that these have already. An entry of a claim that was ever about a function stays left out as a whole (GDR 0025). From the others the history now leaves out each field that a reader may not read.

### In the API

A request is sent from a draft (GDR 0035). Its identifier becomes that of the claim. RegelHet records one fact at a time, so sending records the claim first and then the request:

- Sending the same thing again finishes what stopped halfway, also with another key or by a colleague. Who asked first stays the one who asked. When something is different the second time, the API refuses it. It does not say what, because whoever sends it now may not be allowed to read that. The amount and the rest of a claim that an administrator changed in the meantime count as they are now.
- When RegelHet refuses the claim, the draft is open again and nothing is recorded.
- When the claim is there and the request can never follow, the server withdraws the claim and the text goes on in a new draft. That withdrawal is in the name of who sent the request last. When an administrator has recorded anything about that claim since, it is an expense of the budget and stays.
- Only who asked takes a request back, before the decision. The claim goes too, unless an administrator recorded a promise, a quote or a letter with it. Then only the request goes.

Whoever records the budget assigns a request. Every role may decide, because the mandate says who does. The person who decides has to be able to read the amount, and the API checks that with the assignment and with the decision. One person at a time changes a request. A mandate is not withdrawn while someone decides with it.

Everyone who reads the budget gets the list of requests. A field has the class that it has for the claim in the overview of its year (GDR 0023), and a text that of the text of the claim (GDR 0031):

| Field | Class |
| --- | --- |
| The amount | That of the amount of the claim in the overview. Of a rejected claim that is worked out as if it still counted |
| The description, the explanation, the contractor and the budget line | `inzet` when the claim is or ever was about a function, otherwise `basis` |
| Who benefits, also when that is nobody | `inzet`. Whoever assigns the request or has to decide on it reads it at every level, because this person may not decide |
| The reason of a decision | The same as the description, and also `inzet` when the text was ever used for a function |
| What was available at the decision | `herleidbaar` |
| Who may decide | `basis`, but only whoever assigns the request or has to decide on it reads it. For everyone else it is missing, whatever their level is. Who is not in the list benefits or has a maximum below the amount, so the list would give away both |
| Who asked, who decides, the mandate, the days and the state | `basis` |

## Consequences

- A request names people: who asked, who benefits, who may decide and who decided. This is the decision that GDR 0023 asks for names, for a request alone. The people in a claim are still not named in the budget (GDR 0031).
- Nobody but who asks knows whether a request without a budget line is about a function. The API cannot see it, so everyone reads such a request in full. The screen warns about it.
- Whoever asked reads who benefits only when the level allows it, also on an own request.
- The reason of an approval is in the budget as the reason of a shortfall only when there was one. So who sees only totals reads that the year had a shortfall after that approval, also for a claim about a function. No amount is with it. It is the same with a reason that someone records for a shortfall (GDR 0023).
- Who may decide is in the list also when that person may not read the amount, or has no role any more. The assignment is refused then.
- A level that is lowered after the assignment stops the decision. Someone else has to be assigned.
- An approval can be withdrawn. The request then waits for a decision of the same person again.
- A request can be withdrawn without its claim. The claim stays as an ordinary expense. A new request for it starts without the assignment and the decision of the one before.
- An amount that changes after the approval changes nothing: the approval counts until something that weighs more is recorded.
- A mandate that ends after a decision leaves that decision as it is. So does one that is withdrawn, but then the register no longer says whose mandate it was. The regulation does not guard that, the API refuses such a withdrawal (GDR 0036).
- Facts from before these rules keep counting, and an instance does not have to be emptied. A claim from before can be asked for, assigned and decided on like any other.
- A request that was rejected is asked for again with a new claim and a new identifier.
- RegelHet records a request that does not mention the person who benefits as one without such a person. The API demands the field, also when there is nobody. Whether that is true, nobody can check but who reads the request.
- A quote issued can still be recorded while a request waits, because it claims nothing.
- Who may decide depends on the day, so the list of requests can change overnight without a new fact.
- A request takes the row of its claim, so requests and other claims share the limit of GDR 0027, over all years together. What was rejected keeps that row and takes one of the rejections as well, with the same limit. The request itself, an assignment and an approval take no row of their own.
- What a request adds to the row of a claim makes every overview larger, also when no claim was asked for. RegelHet takes about 225 MB for a year with 100 bare claims, and took 180 MB before.
