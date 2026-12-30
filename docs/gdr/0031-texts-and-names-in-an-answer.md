# GDR 0031: Texts and names in an answer, and who reads them

- Status: accepted
- Date: 2026-12-28

## Context

An overview of RegelHet holds identifiers only (GDR 0005). A screen has to show what a claim or a budget line is about, so the API adds the texts and names from the tables of Grip. The history has to show why something changed, and a fact holds only the identifier of that reason. And whoever records a claim has to choose a contractor by name.

GDR 0023 gives a text the class of the field that refers to it. That is not enough. One text can be the reason of two claims, and then the row that may be read shows what the other row hides. And a claim can leave a function line, while its text still names the person that it was about.

## Decision

An answer about the budget holds fields from two sources: RegelHet, and the tables of Grip. Each field that Grip adds has its data class in `grip.access`, like a field of RegelHet. Without a class there is no answer.

The class of a text goes by the text, and by every fact that was ever recorded:

- A claim was about a function when any fact put it on a function line, on a budget line that Grip does not know, or paid it from a claim that was on one. It does not matter in which year, or whether that fact was corrected or withdrawn. A line counts as a function line when any fact ever called it one.
- The text of such a claim is `inzet`, and stays that. So are its contractor and the name of that contractor.
- The text of a reason is `inzet` when any such claim or any function line ever used it, wherever else it is used.
- The history gives the text of a reason too, for a change in the planning and for a shortfall. It has the same class there as in the budget: `inzet` in the cases above, and otherwise `basis` (GDR 0023).
- The name of a budget line is `inzet` when any fact ever called it a function line, or when no fact says that it is not one. Otherwise it is `basis`.
- The text of a grant is `basis`.

The list of organisations to choose from is no secret. It takes the permission to read the budget, so every role gets it and someone without a role does not. Its fields are `basis`. That an organisation is the contractor of a claim about a function stays `inzet`, and the list does not say it. In a small instance a reader can still work it out, by leaving out every contractor they do see. That is accepted: the list is no secret and the data stays within government.

This adds to GDR 0023 and changes nothing about amounts. The amount of a claim that left a function line is visible again, as GDR 0023 accepts.

## Consequences

- In the history, a reader without function lines sees the change of another line without its reason when a function used that reason too. The missing text tells them that. When it was the reason of a claim about a function, they can also see which claim: the reasons of a shortfall in the budget name the claim and the identifier of its reason. They do not get the text there either.
- A text that is used for a function and for something else disappears for `team_totalen` in both places. Whoever wants to show the second one records it as a text of its own. The example data makes one text of the same words, so there the same reason counts as one text.
- A claim that was put on a function line by mistake keeps its text hidden after the correction. Its amount and its text then have a different class.
- The identifier of a contractor goes together with the name, because another claim can name the same contractor and the list of organisations names them all.
- A line that stopped being a function line keeps its name hidden for `team_totalen`, while its row and its amount are visible. The missing name therefore tells them that the line was once a function line, next to what it costs.
- Every role sees every organisation in the list, also one that no claim names and one that is only the contractor of a claim about a function. For `team_totalen` such an organisation has no visible claim. They can guess why it is there, and the list does not tell them.
- An organisation of one person can have the name of that person. Every role then sees that name in the list.
- What someone read before cannot be taken back. A text was visible until the first fact that used it for a function.
- Nobody checks what someone types. A name in the text of a claim that was never about a function, or of a line that never was a function line, is visible to every role. The same holds for the reason of a change of such a line, for everyone who reads the history. When an amount moves from a function line to another line, the reason of the other line can give away the first one. The help asks not to do that.
- Who sees only totals does not get the history, and reads the reason of a shortfall in the budget as it was typed, unless it was ever used for a function. The server leaves out the amounts of that shortfall for them, and cannot do that inside a text. So a reason must not repeat an amount. The help says so, and nothing checks it.
- Every answer about the budget reads all facts of the instance too, after the overview, so that it knows the facts of every claim in it.
- The activity of a budget line is still an identifier, and so is the reason of a change in the answer about the planning. The planning screen therefore names no activity and gives no reason. The history gives the reason.
- The people in a claim are not named. That needs the decision that GDR 0023 asks for.
