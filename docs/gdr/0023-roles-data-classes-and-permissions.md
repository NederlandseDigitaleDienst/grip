# GDR 0023: Roles, a financial level, and what a total may show

- Status: accepted
- Date: 2026-12-29

## Context

GDR 0006 asks for a data class per field and one function that decides. GDR 0019 says what someone who sees only totals does not get. RegelHet returns everything in one answer, so the server of Grip has to leave fields out.

In a ministry one person can be responsible for a budget in one place, an ordinary member of a team in another and in charge of a dossier elsewhere. Grip will also hold more than money, such as meetings and projects.

## Decision

### Roles

A small fixed set of roles says how someone belongs: `beheerder`, `team` and `meelezer`. A `meelezer` belongs to an organisation outside the team. Roles and their rights are fixed in code. Nobody composes a role, also not an administrator or an instance.

A person can have more than one role at a time, each on behalf of an organisation and each ended on its own. This replaces the point of GDR 0021 that a person has one role at a time. Rights are the sum of the roles that hold.

Beside the role, a financial level says how much of the money someone reads. A `beheerder` always reads everything. The other roles go with every level, so someone outside the team can get totals only as well.

| Level | What is read |
| --- | --- |
| Everything | All amounts, also those that show what one function costs |
| Without function lines | No function line and no amount, contractor or budget line of a claim about a function. What is claimed, expected and available in a year is read |
| Totals only | As below: nothing from which one function can be worked out |

This level hides the rows, not the totals. A total minus the visible rows is what was left out. So with one claim about a function or one function line in a year, the reader can work out what one colleague costs, and also from what is available before and after a claim. That is accepted, because it stays within government.

Where two roles of a person have different levels, the widest one counts.

For now every role holds for the whole instance. A context, such as a department, a team or a dossier, comes later with the role that is given. Rights and levels then count per context. Responsibility for a budget is not a role: it follows from a mandate (GDR 0011).

A new subject, such as meetings or projects, gets its own data classes and permissions. It does not add variants of every role.

### Data classes

A field has one of five data classes, and the level says whether someone reads a class:

| Class | What it holds | Everything | Without function lines | Totals only |
| --- | --- | --- | --- | --- |
| `basis` | What something is, who asked for it, days and reasons | yes | yes | yes |
| `financieel` | Amounts | yes | yes | yes |
| `herleidbaar` | A total from which someone could work out what one function costs | yes | yes | no |
| `inzet` | Who works on it, and every amount of one function | yes | no | no |
| `tarief` | The rate of a person | no | no | no |

Grip has no field with a rate, so nobody can read that class.

An amount is `financieel`, and becomes `herleidbaar` in a year where it would show what one function costs, or `inzet` when it is about that function. For claims this goes further than GDR 0019. A visible total minus the visible rows gives the row that was left out, and the total of today minus that of yesterday gives the claim that was added.

### Totals only

In a year with one claim or more that may be about a function, someone who sees only totals gets:

- no total that is claimed, expected or available, and no shortfall
- no amount of any claim, and no contractor and budget line of the claims about a function
- no claimed or expected amount per budget line, and no amount of the forecast

A claim may be about a function when it is on a function line, or on a budget line that is not in the year, because that can be one of another year. The same holds for an expense that is paid from such a claim, or from a claim that is not in the list, because it was withdrawn.

In every year, two things have no amounts for this level. What is paid on the budget of another year, because RegelHet does not say which line it is on. And a reason for a shortfall, because its amounts belong to an earlier moment.

The server only compares: it adds nothing up and rounds nothing. A field is there as RegelHet gave it, or it is left out.

### Permissions

A route declares one permission. Reading the history goes by the level. Without function lines, it leaves out every claim and budget line that was ever about a function. Only a `beheerder` sees the list of people and gives roles. There is always at least one `beheerder` who can sign in, counted over all roles. Someone without a role can sign in and see who they are, and nothing else.

## Consequences

- A field that is left out is missing from the answer. It is not empty and not zero, so a screen can leave out the box.
- A new field without a data class gives an error instead of a leak.
- A text gets the class of the field that refers to it. The text of a claim on a function line can say who it is about, so it is `inzet`.
- This costs someone who sees only totals the answer that Grip is made for. After the first claim about a function, that person no longer sees what is left of the budget of that year. What stays is the budget with its grants, the planning as far as GDR 0019 allows it, and the list of claims without amounts.
- RegelHet could merge claims until no total shows one function, as it does with function lines. Then this level could show more. That needs a regulation.
- What someone saw before cannot be taken back. When a claim or a budget line only later turns out to be about a function, its amount was visible until then.
- A claim that is moved off a function line shows its amount again to someone who sees only totals, because only the line it is on now counts.
- For the planning GDR 0019 accepts that a total before and after a change shows the change. For claims this decision does not.
- When Grip gets names of who works on something, or rates, this table needs a new decision. Reading `inzet` does not mean that consent was given.
