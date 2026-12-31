# Development

## You need

[uv](https://docs.astral.sh/uv/), [just](https://just.systems/), Node 26 and Podman with a compose provider.

## Start

```bash
just setup   # once per clone: dependencies and the commit hooks
just start   # database, RegelHet, server and screens
```

The screens are on http://127.0.0.1:5610 and the server on http://127.0.0.1:8610. RegelHet is the server from RegelRecht that runs our regulations, see [below](#regelhet). Set `GRIP_DB_PORT`, `GRIP_BACKEND_PORT`, `GRIP_FRONTEND_PORT`, `GRIP_REGELHET_PORT` or `GRIP_REGELHET_TEST_PORT` when a port is taken. The server finds RegelHet at `GRIP_REGELHET_URL`, which `just` sets from `GRIP_REGELHET_PORT`. `just stop` stops the database and RegelHet and keeps the data.

## Signing in

There is no real sign-in yet. `just start` and a preview run an example instance: it has a few invented people, and you sign in as one of them without a password (GDR 0022).

```bash
api=http://127.0.0.1:8610/api/v1
curl $api/personen/voorbeeld
curl --cookie-jar grip.cookies --json '{"persoon": "<id>"}' $api/sessie
curl --cookie grip.cookies $api/ik
```

- `GRIP_EXAMPLE_INSTANCE=true` makes an instance an example. Without it there is no list of invented people and no way to sign in as one of them. Reading who is signed in (`GET /ik`) and signing out (`DELETE /sessie`) work the same on every instance. The server refuses to start as an example when its database holds a person or an organisation that the example did not make.
- The example people are made when they are missing. What you change in them stays.
- `GRIP_SECURE_COOKIE=false` is only for development, where there is no https. The server refuses it when the instance is not an example.

## The names of an instance

Every instance runs the same code, so the code and the regulations name no organisation. They name two roles: the `budgetontvanger`, whose administration this is, and the `budgetverstrekker`, who grants the budget (GDR 0034). Who they are comes from the environment, for the server and for RegelHet:

| Setting | In the example | |
| --- | --- | --- |
| `GRIP_INSTANCE_ID` | `moza` | The identifier of the instance: at most 63 lower case letters, digits and underscores, starting with a letter, and not `reductions` |
| `GRIP_INSTANCE_NAME` | `MOZa` | Its name, on one line |
| `GRIP_GRANTER_ID` | `bzk` | The identifier of who grants the budget, another one |
| `GRIP_GRANTER_NAME` | `BZK` | Their name |

- `just` fills in those of the example. A real instance has no defaults and gets its own identifiers once, before the first fact, because every fact holds them. Generate a code without a name in it for each: `echo "g$(openssl rand -hex 8)"`.
- The server remembers the identifiers when it first starts, in the table `budgetpartij`, and refuses to start with others after that. To play with other ones, use an empty database. The names can change: set them and start again, RegelHet too.
- The first time, the server checks the identifiers with the RegelHet on `GRIP_REGELHET_URL`. A real instance does not start then without it. An example does, and logs that it does not remember them yet.
- `backend/tests/test_instance.py` fails when the code or a regulation names one of the organisations of the example. The worked examples do name them. They hold under any other name, because the tests take the identifiers from the settings: `GRIP_INSTANCE_ID=proef GRIP_GRANTER_ID=gever just test`.

## Access

`backend/src/grip/access/` decides who reads and does what (GDR 0006 and 0023). Nothing else looks at a role.

- A route declares one permission: `Depends(Requires(Permission.MANAGE_PEOPLE))`, or `dependencies=[PUBLIC]` when everyone may use it. The server does not start with a route that declares none.
- A field in an answer has a data class: `naam: Annotated[str, DataClass.BASIC]`. A field from the overview of RegelHet gets its class in `overview.py`. With a field it does not know, the server gives no overview at all. The answers in `budgets.py` name the lowest class a field can have, and a test compares the two.
- `may_read` is the one function that compares a role with a data class.
- `backend/tests/test_budgets.py` checks that no route of the budget tells someone who sees only totals what a function costs. A new route belongs in it.
- `backend/tests/test_access.py` calls every route as every role and as nobody. A new route or field needs no new test there, only a value for a new parameter in a path.
- `backend/tests/test_access_overview.py` compares two years that differ only in what one function costs. Someone who sees only totals has to get the same answer twice. Add a pair for every new amount or total. Another test looks at one year before and after a claim, where no amount that is visible twice may differ.

## The API

Everything is under `/api/v1` and speaks Dutch (GDR 0008). Every answer under `/api/` names the version in `API-Version` and is never stored.

An error is `application/problem+json` with `title`, `status` and `detail` in Dutch, without technical text. A request that does not fit gets 400. For the errors of RegelHet (see the table below) the API answers 400 when it refused, 409 for a reused key, 503 when it gave no answer or was busy, and 502 when the answer cannot be trusted. The log names the kind of error and never its text, which can hold amounts.

`/api/v1/openapi.json` describes the API, with the major version in its server URL. The pre-commit hook `api-design-rules` checks it against the [API Design Rules](https://logius-standaarden.github.io/API-Design-Rules/), so `just check` and CI do. It uses `don-checker` of developer.overheid.nl at rules 2.2.0, both pinned in `frontend/package-lock.json`, and needs no network. `scripts/lint_api.py` lists the findings that are accepted, each with its reason.

### The budget

Every role reads these, and each sees the fields that its role may read:

| Path under `/api/v1/begrotingen/{jaar}` | What it gives |
| --- | --- |
| nothing | Budget, claimed, expected, available, shortfall and its reasons |
| `/claims` | The claims on the budget of the year |
| `/planning` | Budget lines, activities and totals of the planning |
| `/toekenningen` | The grants |
| `/prognose` | What is expected to be paid in the year |
| `/geschiedenis` | What was recorded about the claims and budget lines that were ever in the year. Not for `team_totalen`, and without the grants |

`/api/v1/claims/{id}` gives one claim, with its year, the reasons for a shortfall and its payment periods. A claim that was withdrawn does not exist. RegelHet can record an identifier with a slash, which no address here can read, so the write API has to refuse one.

A field that a role may not read is left out of the answer. It is not set to null. An amount that is there is always the whole amount: the server does not recalculate it from what the role does see. A table of which the role may read no row is empty. A null is a value that is not there, such as the end date of a structural grant. Amounts are whole cents, as RegelHet gave them.

Each request asks RegelHet for the whole overview of the year, which takes seconds for a large year. Nothing is kept yet. When a fact is recorded between two requests, a total and its parts, such as the budget and its claims, can come from different moments.

## The tables

The database holds what can be changed: people, organisations, roles and texts (GDR 0021). A test refuses a column for an amount or a status, because those come from RegelHet.

- `backend/src/grip/db/models.py` describes the tables, `backend/src/grip/db/migrations/versions/` builds them. A test fails when the two differ. It does not compare the `CHECK` constraints, so test each of those.
- Write a migration by hand and start from the last one. `just start` runs them, and so does `just migrate`.
- `just alembic downgrade -1` undoes the last one. Its rows are gone then. `0003` cannot be undone once the server has remembered its identifiers.
- Without `just`, alembic needs the same settings as the server: `GRIP_DATABASE_URL`, `GRIP_REGELHET_URL` and the four [names of the instance](#the-names-of-an-instance).
- The tests make a database of their own beside yours and remove it afterwards.
- RegelHet keeps its facts in the schema `regelhet` of the same database. Never read or write there: ask RegelHet.

## RegelHet

RegelHet is part of RegelRecht. Its server runs the regulations in `regelhet/`, keeps the facts and does the sums (GDR 0012). `regelhet/versie.env` pins the version (GDR 0017). The first start builds it, which takes about ten minutes.

- `regelhet/bron.yaml` lists what RegelHet loads. `regelhet/start.sh` adds the case and the cells with the names of the instance. RegelHet reads names only from files, so the script writes the few files that hold one to `/tmp` in the container. The folder itself stays read-only and the same for every instance.
- Set `competent_authority` in a regulation to a role, such as `{name: budgetontvanger, type: CATEGORY}`, never to an organisation. A regulation that needs the identifier of the instance reads `kenmerk_van_ontvanger` of `instantie`.
- `regelhet/rekenvoorbeelden/` holds the worked examples: Gherkin in Dutch, so an administrator can read them. `backend/tests/test_worked_examples*.py` play them over HTTP, one file per subject. Every rule gets one, with invented amounts.
- `backend/tests/test_withdrawals.py` generates histories in which facts are withdrawn, and checks that the rest counts the same. Add every new kind of fact to it.
- `just regelhet-check` tells whether RegelHet can run them. RegelHet reads them when it starts, so run `just start` again after a change.
- The tests use a RegelHet of their own, with a database in memory, because they empty it.
- Read amounts with `POST /api/formulier/systeem` on article 1 of `budget`. It records nothing, and submitting that article is refused. The answer is one object, `systeem.overzicht`.
- Treat null in the answer as an error, except in the columns that `MAY_BE_EMPTY` in `backend/src/grip/regelhet/client.py` lists.
- RegelHet reads every fact again for every field it fills, so keep the overview one field. It also runs an article again for every output another article asks, so let an article with long tables return one object. With 100 claims it answers in about a second. With 300 claims, 30 budget lines and payment periods it takes four to ten seconds, so read it once and keep the answer until the next fact or the next day.
- RegelHet has no real sign-in and listens on 127.0.0.1 only. Never publish its port.
- Its clock stands still. Set it to today with `PUT /api/backoffice/klok` before you read or write (GDR 0017). The server does that itself and never sets it back. It stops when the clock is more than one day ahead, so after playing with a later day you have to set it back by hand.

### From the server

Only `backend/src/grip/regelhet/` talks to RegelHet (GDR 0024). The server has one client, for the address in `GRIP_REGELHET_URL`. The routes of the budget read through it, and no route records yet.

```python
regelhet = RegelHet(settings.regelhet_url, settings.instance_id, settings.granter_id)
claim = regelhet.record(person_id, key, "claim_op_budget#1#CLAIM", fields)
regelhet.record(person_id, other_key, "claim_op_budget#8#INTREKKING", origin, about=claim)
overview = readable_overview(role, regelhet.overview(2027))
```

- Make one `RegelHet` per server and share it. It keeps the sessions, sets the clock and records one fact at a time.
- The key is a UUID that comes with the request of the user, so that sending the same request again records nothing twice.
- `vastgelegd_door` is filled in for you, and `namens` in a fact about a grant. The other fields are yours, also `rol`.
- `regelhet.chronicle()` gives every fact of the instance, with amounts. Give it to nobody without a check on the role, see `history.py`.
- It gives one of these errors, all of them a `RegelHetError`:

| Error | What happened | Recorded? | What to do |
| --- | --- | --- | --- |
| `RefusedError` | The regulation refuses the fact, it refers to an unknown one, or Grip does not know the regulation | No | Tell the user |
| `BusyError` | Others kept recording | No | Send it again with the same key |
| `KeyReusedError` | The key belongs to another fact or another person | Not this fact | Use a new key |
| `UnavailableError` | No answer, or RegelHet failed | Perhaps | Send it again with the same key |
| `UnexpectedAnswerError` | An answer that Grip cannot trust, such as an unknown amount | Yes when `recorded` has its identifier, otherwise perhaps | Look into it |

Never add up, subtract or round in the server, also not for a screen. `backend/tests/test_no_sums.py` looks for sums, and for `int()` and formats that round. It is a tripwire and does not find everything. It cannot know what is an amount, so a sum about something else, such as a moment, gets a line there.

### Recording facts

Send an `Idempotency-Key` with every write. Without it, a change that is sent again comes last and undoes a later one.

A fact is changed by a fact that refers to it (GDR 0004):

- `WIJZIGING`: it really changed, such as an amount that was raised.
- `CORRECTIE`: the fact held a typing error.
- `INTREKKING`: the fact never counted, or does not count any more. It cannot be withdrawn itself: record the fact again, a claim or an addendum with a new identifier.

A change and a correction name everything again, so an optional field that is left out becomes empty. The one recorded last counts, also when its own date is earlier. What they cannot change, such as the recipient of a grant or the kind of a claim, needs a withdrawal and a new fact.

A withdrawal takes away one fact, and with it what was added to that fact. A correction of a change comes in the place of that change, so it still counts when only the change is withdrawn: withdraw both to get back to what stood before.

Grants are facts of the granter, with `toekenning_budget`, over `/api/backoffice/beheer/vastleggingen`. Claims are facts of the instance, with `claim_op_budget`, over `/api/backoffice/vastleggingen` (GDR 0018 and 0020):

| Fact | Refers to | Can be changed by |
| --- | --- | --- |
| `1#CLAIM` | nothing | change, correction |
| `2#GRONDSLAG` promise, `3#GRONDSLAG` quote issued | the claim | change, correction |
| `4#GRONDSLAG` quote accepted, `5#GRONDSLAG` letter | the claim | addendum, correction |
| `6#ADDENDUM` | the quote accepted or the letter | correction |
| `7#REDEN_TEKORT` | a claim that counts in the year with the shortfall | correction |
| `21#BETAALPERIODEN` | the claim | change, correction |

`8#INTREKKING` withdraws each of them and nothing else. A withdrawn claim takes everything that refers to it along. Its identifier, like that of a withdrawn addendum, stays taken and is refused.

A fact never stores an unknown value. RegelHet lets a check on an unknown value pass, so the tests refuse such a fact.

The planning is also of the instance, with `planning_budget`, over the same path (GDR 0019):

| Fact | Refers to | Can be changed by |
| --- | --- | --- |
| `1#BEGROTINGSREGEL` with the submitted amounts | nothing | correction |
| `2#WIJZIGING` with the current amounts and a reason | the line | correction, or a new change |

`3#INTREKKING` withdraws both and nothing else. The identifier of a withdrawn line stays taken. The change that was recorded last counts, and after a withdrawal the one before it. A change is added to the line, so withdrawing it takes its corrections along.

The regulation refuses an incomplete or impossible fact. RegelHet cannot refuse these, so the server of Grip has to check them before it records:

- A name, typed text or only spaces where an identifier belongs, also in `basis` and `rol`.
- An unknown recipient, source, person, role, contractor, activity or reason.
- A second grant or claim with another identifier for the same promise.
- A change of a grant that was withdrawn. It is recorded and counts for nothing.
- An end date before the first year of the grant.
- A basis weaker than the one that counts. It is recorded and changes no amount.
- A budget line that is added after the plan was submitted, with a submitted amount. It has to start at zero and get its amount with a change.
- A claim on a budget line that does not exist, or not in that year. RegelHet counts it as a claim without a line.
- Payment periods that do not add up to the amount of the claim, or that overlap. The forecast shows what is not divided and what is divided too much, and shows no overlap.
- More than 1000 claims, or other facts of one kind. The limit counts all years together, and what was withdrawn keeps its place. RegelHet accepts the fact and from then on answers nothing, for no year at all. A withdrawal does not repair that, so stop well before it. With more than 1000 withdrawals it still answers, but refuses every new claim or budget line.
- Who is allowed to record or read. RegelHet gives every reader every amount, also of a function line. Never pass its answer on without `readable_overview`, see Access.

A refusal comes back as an English technical text. The server of Grip gives the user a Dutch one.

## Checks

`just setup` also installs a pre-push hook that checks every commit of every pushed ref. Run it again after a change to the check. A commit and a merge run the checks on secrets and real data, Ruff, ESLint and the lint of the design system. `just check` runs them over the whole repository, except for secrets: those are only scanned in what is staged, and by CI in every commit. `git cherry-pick`, `git rebase` and `git am` run no commit checks, the pre-push check still looks at their files.

 `just types` checks the types and `just test` runs the tests.

## Real data

Real budgets, people and contracts never enter this repository (GDR 0013). Keep real files outside the repository folder. No instance holds real data yet: GDR 0017 says what has to be solved first.

Invented example data belongs in the tests and in the worked examples in `regelhet/rekenvoorbeelden/`. The other files in `regelhet/` are configuration and hold no data: the facts are in the database. The invented people of an example instance are in `backend/src/grip/example_instance/setup.py`.

The check is deny by default. A file is accepted only when its path is a known kind of source file, or when its exact content is listed in `scripts/data-files.sha256`. Add a fictional fixture there with the output of `shasum -a 256 <path>`. A new kind of source file needs a line in `scripts/check_data_files.py`.

You can list private names, references and amounts in `~/.config/grip/private-terms.txt`, one per line, three characters or more. That file stays on your machine. A commit that contains one of them is refused, without repeating it.

The check cannot see:

- a few real amounts or names typed into code or text, unless they are in your private terms
- tables of seven rows or fewer, or data rewritten as code
- amounts below one hundred without a currency sign, HTML tables, JSON lines and prose
- a list of names without email addresses
- tables inside lock files
- secrets, at the moment of pushing. GitHub refuses the kinds it knows
- a real file that someone adds to the list of allowed files
- commits and pushes made with `--no-verify`, edits on github.com and clones without `just setup`
- the text of pull requests and issues, screenshots and branch names

Review a change to the check itself, to the list of allowed files, to the hooks or to the workflows with extra care.

If real data was pushed, stop and tell a maintainer. Deleting it does not undo publication.

## Checks in CI

Every pull request and every push to `beta` runs the commit checks, the checks on real data and secrets over every commit, the types, the tests and the build of the screens. The versions come from the lock files and `.nvmrc`. The version of gitleaks is written in both `.pre-commit-config.yaml` and the workflow, and the database image in both `compose.yml` and the workflow: change them together. RegelHet is built once per version and kept in the cache of GitHub Actions.

The workflow has no secrets and never runs on a self-hosted runner, so a pull request from a fork reaches no secrets and no machine of a maintainer.

## Dependency updates

Updates arrive as pull requests to `beta`. Nothing is merged automatically.

- Renovate runs every Monday as a workflow on GitHub (`.github/workflows/renovate.yml`), with the rules in `.github/renovate.json`. It updates the Python and npm packages, the images in compose files and Containerfiles, the commit hooks, `.nvmrc`, `.python-version` and the commit of RegelRecht in `regelhet/versie.env`. A direct package waits three days after its release.
- Indirect packages move when Renovate rebuilds the lock files, also on a Monday. That does not wait three days, so read what changes.
- The image of Renovate itself is in `.github/renovate-image/Containerfile`. Renovate proposes a new one at most once a month.
- Dependabot updates the actions in the workflows (`.github/dependabot.yml`), because the token of a workflow cannot change workflow files.

What the owner does:

- Once: check that "Allow GitHub Actions to create and approve pull requests" is on, under Settings, Actions, General. For security updates, also turn on Dependabot alerts.
- On a pull request of Renovate: read the change, then select "Approve workflows to run". The checks wait for that, again after every new commit of Renovate.
- Follow the note in the pull request. Versions of uv, gitleaks and the PostgreSQL image are also written in `.github/workflows/checks.yml`, which Renovate cannot change. A commit of your own on the branch makes Renovate leave that branch alone.
- A new RegelRecht commit is high risk (GDR 0017).
- A commit hook is pinned to a commit with `# frozen: <tag>` behind it. Renovate needs that exact comment.

Run Renovate by hand with "Run workflow" on the Actions page. The RegelRecht commit is only proposed on a Monday. GitHub switches a scheduled workflow off after 60 days without activity in the repository.
