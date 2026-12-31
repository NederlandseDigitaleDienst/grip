# Grip Decision Records

A GDR records a choice that binds others: what the situation was, what was decided and what follows from it. It covers more than architecture.

A new GDR gets the next number and the status `accepted`, which takes effect when its pull request is merged. From then on it is not rewritten: a new one supersedes it, and the old one gets the status `superseded by GDR NNNN`.

| GDR | Decision | Status |
| --- | --- | --- |
| [0001](0001-python-fastapi-and-vue.md) | Python with FastAPI on the server, Vue 3 for the screens | accepted |
| [0002](0002-a-deployment-per-instance.md) | Every instance is deployed on its own, on the same code | accepted |
| [0003](0003-one-owner-per-piece-of-data.md) | Every piece of data has one owner, elsewhere a reference | accepted |
| [0004](0004-facts-are-the-source.md) | Every action is a recorded fact | accepted |
| [0005](0005-no-names-in-facts.md) | No names or typed text in facts | accepted |
| [0006](0006-data-classes-and-one-access-function.md) | Every field has a data class, one function decides who reads it | accepted |
| [0007](0007-stable-identity.md) | A person and an organisation have a stable identity | accepted |
| [0008](0008-screens-use-the-public-api.md) | Screens use only the public API, in Dutch, with English code | accepted |
| [0009](0009-whole-cents-derived-in-one-place.md) | Amounts in whole cents, derived amounts calculated in one place | accepted |
| [0010](0010-shared-documents-and-facts.md) | Long texts are written together, amounts and decisions change by fact | accepted |
| [0011](0011-decisions-require-a-mandate.md) | A decision requires a mandate and names its basis | accepted |
| [0012](0012-rules-live-in-regelrecht.md) | Rules, flow and sums live in RegelRecht | accepted |
| [0013](0013-public-repository-fictional-data.md) | A public repository with fictional data only | accepted |
| [0014](0014-small-pull-requests-to-beta.md) | Small pull requests to `beta`, reviewed by risk | accepted |
| [0015](0015-what-counts-against-the-budget.md) | What counts against the budget | accepted |
| [0016](0016-previews-run-locally-in-containers.md) | Previews run locally in containers | accepted |
| [0017](0017-regelrecht-is-pinned-to-a-commit.md) | RegelRecht is pinned to a commit and built by us | accepted |
| [0018](0018-how-a-claim-counts.md) | How a claim counts | accepted |
| [0019](0019-planning-and-totals.md) | The planning, and what a total may show | accepted |
| [0020](0020-payment-periods-and-forecast.md) | Payment periods and the forecast | accepted |
| [0021](0021-people-organisations-and-texts.md) | The tables for people, organisations, roles and texts | accepted |
| [0022](0022-signing-in-on-an-example-instance.md) | Signing in as an invented person, only on an example instance | accepted |
| [0023](0023-roles-data-classes-and-permissions.md) | Fixed roles, a financial level, and what a total may show | accepted |
| [0024](0024-one-client-for-regelhet.md) | One client talks to RegelHet, in the name of the person who acts | accepted |
| [0025](0025-reading-the-budget.md) | How the budget and its history are read | accepted |
| [0026](0026-what-a-new-claim-would-do.md) | What a new claim would do is computed by RegelHet | accepted |
| [0027](0027-how-a-request-becomes-a-fact.md) | How a request becomes a fact | accepted |
| [0028](0028-every-change-of-a-role-is-a-fact.md) | Every change of a role is a fact, and access reads the table | superseded by GDR 0033 |
| [0029](0029-real-data-is-checked-in-a-throwaway-instance.md) | A real budget is checked in a throwaway instance | accepted |
| [0030](0030-an-export-holds-the-whole-instance.md) | An export holds the whole instance and goes only into an empty one | accepted |
| [0031](0031-texts-and-names-in-an-answer.md) | Texts and names in an answer, and who reads them | accepted |
| [0032](0032-a-signal-says-only-that-something-changed.md) | A signal tells open screens that something changed, and never what | accepted |
| [0033](0033-every-giving-and-ending-of-a-role-is-a-fact.md) | Every giving and ending of a role is a fact, and access reads the table | accepted |
| [0034](0034-regulations-name-roles.md) | Code and regulations name roles, an instance keeps its identifiers | accepted |
| [0035](0035-an-explanation-is-written-together.md) | An explanation is written together, and fixed when the request is sent | accepted |
| [0036](0036-the-mandate-register.md) | A mandate belongs to a function, and both are facts of the instance | accepted |
| [0037](0037-a-request-is-a-claim-that-someone-decides-on.md) | A request is a claim that someone with a mandate decides on | accepted |
