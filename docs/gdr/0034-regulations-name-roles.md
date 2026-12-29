# GDR 0034: Code and regulations name roles, an instance keeps its identifiers

- Status: accepted
- Date: 2026-12-29

## Context

Every instance runs the same code (GDR 0002), but the code and the regulations named one instance and the organisation that grants its budget. RegelHet, the server from RegelRecht that runs our regulations, keeps facts per party, in what it calls a cell. The identifier of the cell is in every fact, and RegelHet uses it to link servers. Two instances with the same identifier could not be told apart, and a fact is never changed afterwards.

## Decision

The code and the regulations name two roles and no organisation: the `budgetontvanger`, whose administration the instance is, and the `budgetverstrekker`, who grants the budget. In RegelRecht these are categories of authorities.

- An instance gets four settings: an identifier and a name for itself and for its granter. They have no default.
- The two identifiers are chosen at setup, before the first fact, and never change. The server remembers them in its database when it first starts, and refuses to start when the settings say something else. The two names may change: the server takes over what the settings say.
- Before it remembers the identifiers, the server asks RegelHet whether it runs for the same two. If RegelHet does not answer, nothing is remembered and the server does not start. Only an example instance starts without it, and remembers them at a later start.
- An identifier is the place of an administration in RegelHet. It is not the organisation: that is a row in our own table with a random identifier of its own (GDR 0007 and 0021), next to its TOOI or chamber of commerce number. A real instance gets a generated code for each, without a name in it, because a name can change and a fact cannot. It starts with a letter, as RegelHet uses it in paths and files. The invented example keeps identifiers that can be read. The code accepts both and gives no meaning to what is in it.
- The settings are the source for RegelHet too. RegelHet reads names only from files, so a small script writes those files when its container starts. The regulations stay mounted read-only, and RegelHet itself stays unchanged (GDR 0017).
- One regulation, `instantie`, holds the identifier of the instance, because the regulation of the budget has to know which grants are meant for it. The script fills it in.

A test fails when the code or a regulation names one of the organisations of the example.

## Consequences

- The regulation `budget_moza` is now called `budget`. The example keeps the identifiers `moza` and `bzk`, so what was recorded there still counts.
- An identifier has to be unique among all instances that will ever be linked. Grip cannot check that. A generated code is unique in practice.
- Nothing links the two identifiers to a row for an organisation yet. When something needs that, it can be added beside them without changing a fact.
- For now an instance has one granter. For each role RegelHet asks one party, and it refuses when there are two.
- More granters can come later without changing a recorded fact. Every fact about a grant names its granter: it is kept with the facts of that granter, and the server fills in `namens` itself. A second granter would get a role and a regulation for grants of its own, and the regulation of the budget would add up both. The settings, the table that remembers them and the server have to grow with it.
- The server and its RegelHet must get the same settings. RegelHet refuses a fact for a party it does not know, and the server refuses an overview from a RegelHet with other identifiers. Otherwise that would show an empty budget.
- The server does not start without a database, or before the migrations have run. The migration that makes the table cannot be undone once it holds the identifiers.
