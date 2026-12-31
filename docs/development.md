# Development

## You need

[uv](https://docs.astral.sh/uv/), [just](https://just.systems/), Node 26 and Podman with a compose provider. [RegelHet](#regelhet) may take 2 GB, so give the Podman machine at least 4 GB.

## Start

```bash
just setup   # once per clone: dependencies and the commit hooks
just start   # database, RegelHet, server and screens
```

The screens are on http://127.0.0.1:5610 and the server on http://127.0.0.1:8610. RegelHet is the server from RegelRecht that runs our regulations, see [below](#regelhet). Set `GRIP_DB_PORT`, `GRIP_BACKEND_PORT`, `GRIP_FRONTEND_PORT` or `GRIP_REGELHET_PORT` when a port is taken, and for the tests `GRIP_TEST_DB_PORT`, `GRIP_REGELHET_TEST_PORT` or `GRIP_REGELHET_IMPORT_TEST_PORT`. The server finds RegelHet at `GRIP_REGELHET_URL`, which `just` sets from `GRIP_REGELHET_PORT`. `just stop` stops the database and RegelHet and keeps the data.

## Signing in

There is no real sign-in yet. `just start` and a preview run an example instance: it has a few invented people, and you sign in as one of them without a password ([GDR 0022](gdr/0022-signing-in-on-an-example-instance.md)).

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

Every instance runs the same code, so the code and the regulations name no organisation. They name two roles: the `budgetontvanger`, whose administration this is, and the `budgetverstrekker`, who grants the budget ([GDR 0034](gdr/0034-regulations-name-roles.md)). Who they are comes from the environment, for the server and for RegelHet:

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

## Example data

With `just start` running:

```bash
just voorbeeld
```

It fills the example instance with invented data through the API: grants over three years that start with this one, budget lines with two changes, claims in every way they count, payment periods, and a shortfall next year with its reason. There are two functions with a mandate: Bo Beheer decides without a maximum, also on an own request, and Mees Meelezer up to 5,000 euro. Tess Team has a draft and three requests: one that Bo has to assign, one that waits for Mees and one that Mees rejected. A request of Bo is approved. The script signs in as each of them for their own part. A second run in the same year records nothing, because each request has a key that follows from its name. What you record yourself stays. After a change to the script, or in a new year, a key can belong to something else, and Grip then refuses it. Start with an empty database in that case: `just stop`, then `podman volume rm` the volume whose name ends in `_database`.

Give the address for another example instance, such as a [preview](preview.md): `just voorbeeld http://127.0.0.1:9412`.

## The domain

The words on the screens are explained to users in the help. The rules behind them are in the regulations in `regelhet/`, with worked examples in `regelhet/rekenvoorbeelden/`, and in these decisions: what counts against the budget ([0015](gdr/0015-what-counts-against-the-budget.md), [0018](gdr/0018-how-a-claim-counts.md)), the planning ([0019](gdr/0019-planning-and-totals.md)), payments ([0020](gdr/0020-payment-periods-and-forecast.md)) and who reads what ([0023](gdr/0023-roles-data-classes-and-permissions.md)).

## The screens

`frontend/src/` has no router and no store. `App.vue` is the shell with who is signed in, and `SignInScreen.vue` signs in on an example instance. A year has four screens, and `?deel=` in the address picks one: `OverviewScreen.vue` the budget (without `deel`), `PlanningScreen.vue`, `ForecastScreen.vue` and `HistoryScreen.vue`. The tabs in `PartTabs.vue` are ordinary links, so another part is another page. `PeopleScreen.vue` has the people and their roles, `MandateScreen.vue` the mandates, and `RequestsScreen.vue` the requests for an expense of all years. Those three are not about a year, but their address keeps the year for the way back.

`RequestsScreen.vue` shows one of three views, by the address: the list (`RequestList.vue`), a draft (`?concept=`, `DraftView.vue`) or a request (`?aanvraag=`, `RequestView.vue`). The id of a draft is also that of its request, so a link to a draft that was submitted shows the request. The panels are `NewDraftSheet.vue`, `SubmitSheet.vue` and `DecisionSheet.vue` (assign, approve, reject), and `ConfirmDialog.vue` asks before a draft is removed or a request withdrawn. A draft has the shared explanation of `SharedText.vue`. `SubmitForm.vue` waits for its `settled()` before it sends, through `DraftView.vue`, which answers itself once the text is fixed. `fixed` also comes to the tab that sends, so it only reads the draft again: the request is only opened when `/aanvragen` has it. A draft with `vastgezet` has a fixed text and no request, and offers to submit again. When `fixed` or `gone` says that words were not stored, the editor stays on the screen, also when the draft is gone, so they can be copied. A submitted one is shown in a read-only `nldd-rich-text-editor`, which draws the markdown without making HTML of typed text and gives no link with an unsafe scheme. `useRead` in `requests.ts` is what `useYearData` is for a screen that is not about a year.

- While a request waits for its decision, the overview offers only an issued quote for its claim (`BasisForm.vue`), with a link to the request.
- The overview says at the top how many requests wait for the reader, and asks `/aanvragen` for that after its own year. `PartTabs.vue` asks it too, to know whether there is a tab.
- Who decides is the person in `beslisser`, and who asked the one in `aanvrager`. Whoever gets `/personen` can assign. These only choose what is shown: the API decides what is allowed.
- An approval sends the amount that was on the screen. After a refusal the panel reads again, and says when the amount or the state changed. Only the API knows whether an approval needs a reason, so after a refusal the field for it is there. After an unknown outcome the whole same request goes out again, with its mandate and its key. A view with such a form stays mounted and hidden when another one is on the screen (`RequestsScreen.vue`), so Back does not drop it, and the screen does not sign out while there is one.

The panels that write are built on `FormSheet.vue`, which keeps a form that was not finished:

- `ClaimSheet.vue` with `ClaimForm.vue` records a claim, from the overview.
- `BasisSheet.vue` with `BasisForm.vue` adds a basis to a claim that exists, such as a promise or an assignment letter. A claim on the overview opens it. It offers only a basis that is heavier than the one that counts, while the API takes any.
- `GrantSheet.vue` with `GrantForm.vue` records a grant, from the overview. In an empty year it is the primary action. It names one amount for each year from the year on the screen, without gaps (`YearAmounts.vue`), and `FormEnd.vue` is its end with the failure and the button. A grant has no route to correct it, and the form says so. After an outcome that is not known, "Begin opnieuw" closes the panel and reads the year again, so no empty form invites a second one.
- `NewLineSheet.vue` with `NewLineForm.vue` adds a budget line, from the planning. The API names no activity, so an activity that exists is offered by the names of its lines in the year of the screen (`activities.ts`). Another year starts without them, and so without a way to choose the same activity. What can be chosen is fixed once the form was sent, so the same request can go out again, and "Begin opnieuw" then works as for a grant. A planning without lines reads the grants of the year too, to say whether the grant or a budget line comes first.
- `LineSheet.vue` with `LineForm.vue` changes the amounts of a budget line, with a reason and a source, from the planning.
- `MandateSheet.vue` with `MandateForm.vue` adds a mandate. It records the texts of the function and the source first, and then the mandate.
- `MandateChangeSheet.vue` with `MandateChangeForm.vue` adds a person to a function, ends a mandate or a person in a function, withdraws that last day so it can be recorded again, or withdraws the mandate or the person as a whole. Withdrawing a last day names the day that was shown, also on a retry. When another day counts by then, the API answers 409, the form sends nothing more and the mandates are read again. While a change is kept, the screen offers that change only, as the overview does for a basis. After an outcome that is not known, "Begin opnieuw" closes the panel and reads the mandates again, as for a grant.

The mandates are listed per function (`mandates.ts`). The API names no functions of their own, so the functions to choose from are those of the mandates and people that the screen shows. A function whose mandates and people were all withdrawn is gone from the list. What holds is the `geldt` of the API. The clock of the browser only decides between the words for what has ended and what has not started.

For all screens:

- `help/HelpSheet.vue` is the help for users, behind "Hulp" in the bar on every screen, also before signing in. It is a panel, so the screen stays as it is. The claim panel is modal and has to be closed first, and a claim that was not sent starts empty when it is opened again. A change to what a screen shows changes the help in the same pull request.
- `year.ts` follows the year in `?jaar=`. A screen that only reads takes `useYearData`, which also handles the turn, a year that was left and an ended session.
- A screen asks for the parts of a year one after another. Each request makes RegelHet compute the whole year, and the server takes those [in turns](#from-the-server), so a screen that asks them all at once only takes places from others. Everything that asks RegelHet for a year waits for its turn with `inTurn` in `turn.ts`, also a preview and a write.
- A screen reads again when something was recorded ([GDR 0032](gdr/0032-a-signal-says-only-that-something-changed.md)). `useYearData` does that, and any other screen calls `useLiveRefresh` in `live.ts`. A panel in which someone fills something in has to pause it. Wait for the promise that it returns before the first reading, so nothing that is recorded in between is missed. Reading in the background keeps what is shown until the new answer is there. In the tests `signalHarness.ts` takes the place of the stream, and `signal('another value')` sends a signal.
- A form writes with `writer()` in `recording.ts`, one per form that is filled in. The same content gets the same `Idempotency-Key` and is not sent again after it succeeded. After an answer that leaves the outcome unknown, the form is locked, so only the same request can go out. An answer that cannot be read and an unexpected error count as unknown too. A form that was sent and did not end well stays, also when its panel is closed or the session ended, until it is finished or given up with "Begin opnieuw". A form for a basis that may have recorded something closes when it is given up, so the overview is read again. The browser warns before the page is left then, because the keys go with it.
- Whoever gets the people from `/personen` sees the buttons to record a claim, to record a grant, to add a basis and to add or change a budget line. The API decides who that is. The contractors to choose from are the organisations of the roles of those people and of the claims of the year, because the claim form does not ask `/organisaties` yet.
- A change of a budget line names every year of the line again, and a year that is left out gets nothing. The form reads the history to find those years and fills in what each planning holds now. Nothing checks that nobody else changed the line in the meantime, so the last change counts.
- A claim is recorded on a budget line of its year, from `/planning`, or with an explicit "Geen begrotingsregel". Nothing is chosen beforehand. Access treats a claim without a line as not about a function, unless it is an expense paid from an assignment on a function line ([GDR 0023](gdr/0023-roles-data-classes-and-permissions.md)), so a claim about a function has to name the line of that function.
- Whoever gets `/aanvragen` gets the tab to the requests, whoever gets the people from `/personen` the tab to the people screen, whoever gets `/mandaten` the tab to the mandates, and whoever gets `/begrotingen/{jaar}/geschiedenis` the tab to the history. All are asked after what the screen itself asks. So every screen but the history itself reads the history once more, only to know whether there is a tab.
- The history holds identifiers. The screen asks for the claims, the planning, the organisations and the people only to put a name in their place, and leaves out what none of them names. Only the text of a reason is in the history itself.
- `RoleSheet.vue` is the panel with the roles of a person. It gives a role and ends one, and `roles.ts` has the Dutch names. A role takes no key, because the server keeps a change that waits ([Changing a role](#changing-a-role)). So the form is not kept: after an unknown outcome only the same change can go out until "Begin opnieuw" or until the panel is closed, and the screen reads the people and the differences again after every attempt.
- Typed text goes in a slot of a component, because an attribute such as `text` reads `**` as bold.
- A screen shows amounts as the API gave them. It never adds or subtracts, and `euros` in `format.ts` only moves the point in the text.
- The rules for the screens are in [ontwerp.md](ontwerp.md).
- The heading of the overview says what is still available, from `beschikbaar` or `tekort`. When the API left an amount out, the screen says so.
- `YearMenu.vue` chooses the year and `years.ts` reads it from the address. An empty overview without `?jaar=` looks up to two years either way with `nearest.ts` and offers the first that has something, at the cost of a computation for each year that it looks at. It does that after the empty year is shown and does not wait for a turn, so a slow year holds up nothing.
- A field that the API left out has no row, column or box.
- A claim stands behind a total when the API gives it an amount that is not zero for that total.

## Access

`backend/src/grip/access/` decides who reads and does what ([GDR 0006](gdr/0006-data-classes-and-one-access-function.md) and [0023](gdr/0023-roles-data-classes-and-permissions.md)). Nothing else looks at a role or a level.

A person has any number of roles, each with a level that says how much of the budget it shows. `SignedIn.access` holds them all, and what someone may do is the sum of them. The roles and levels are a fixed list in the code: a new subject gets its own data classes and permissions, not variants of the roles.

- A route declares one permission: `Depends(Requires(Permission.MANAGE_PEOPLE))`, or `dependencies=[PUBLIC]` when everyone may use it. The server does not start with a route that declares none. A WebSocket declares `Depends(RequiresOnSocket(...))`, which also refuses other sites and holds no connection to the database. Where the cookie needs https, the page that opens it does too.
- A field in an answer has a data class: `naam: Annotated[str, DataClass.BASIC]`. A field from the overview of RegelHet gets its class in `overview.py`. With a field it does not know, the server gives no overview at all. A field that Grip adds from its own tables gets its class in `ADDED` in `texts.py`, and without one there is no answer either. The mandate register has its names and its other fields together in `REGISTER` in `overview.py`. The answers in `budgets.py` name the lowest class a field can have, and a test compares the two.
- `may_read` is the one function that compares what someone has with a data class. A level decides that, and never a role.
- `person.acts_as(permission)` gives the role that a fact names: the earliest one that gives the permission.
- `backend/tests/test_budgets.py` checks that no route of the budget tells someone who sees only totals what a function costs, and that nobody without function lines gets an amount of one. A new route belongs in it.
- `backend/tests/test_access.py` calls every route as every role with every level, and as nobody. A new route or field needs no new test there, only a value for a new parameter in a path.
- `backend/tests/test_access_overview.py` compares two years that differ only in what one function costs. Someone who sees only totals has to get the same answer twice. Add a pair for every new amount or total. Another test looks at one year before and after a claim, where no amount that is visible twice may differ.

### Changing a role

A role is a row in `roltoekenning`, which access reads. That it was given is a fact in RegelHet, and that it ended is another one ([GDR 0033](gdr/0033-every-giving-and-ending-of-a-role-is-a-fact.md)). Only `backend/src/grip/roles.py` changes one, so go through it: never add a row to `roltoekenning` in another place, except where an example makes its people.

| Path under `/api/v1` | What it does |
| --- | --- |
| `POST /personen/{persoon}/rollen` | Gives a role beside the others, with a level in `budgetinzage`. The same role on behalf of the same organisation with another level is refused until the first one ends |
| `DELETE /personen/{persoon}/rollen/{roltoekenning}` | Ends one role |
| `GET /rolverschillen` | Where the facts and the table disagree |
| `POST /rolverschillen/herstel` | Finishes the change that is ready, records what the table says about the grants that `roltoekenningen` names, in the name of who sends it, and lets go of a change of them that was stopped. It refuses `wijkt_af` and a grant that ended without a fact. The answer is what is left |

None of these takes a key, because Grip makes the key of a role itself. Without RegelHet a change does nothing, or stays ready, and the answer says which. The same request again finishes it. Asking for what is so already gets 200, also without RegelHet, unless Grip knows of a difference that is left. Then it is 503.

```bash
curl --cookie grip.cookies $api/rolverschillen
curl --cookie grip.cookies --json '{"roltoekenningen": ["<id>"]}' $api/rolverschillen/herstel
curl --cookie grip.cookies --json '{"rol": "meelezer", "budgetinzage": "alleen_totalen", "organisatie": "<id>"}' \
  $api/personen/<id>/rollen
curl --cookie grip.cookies --request DELETE $api/personen/<id>/rollen/<id>
```

An empty list finishes the change that is ready and records the roles that Grip gave itself. For a difference `wijkt_af`, end the role or give it again.

Role changes take turns over all servers. One that waits longer than ten seconds gets 503, and so does the sixth at the same moment on one server. A turn has a connection of its own, so give the connection of the request back first, as `taking_a_turn` in `people.py` does.

## The API

Everything is under `/api/v1` and speaks Dutch ([GDR 0008](gdr/0008-screens-use-the-public-api.md)). Every answer under `/api/` names the version in `API-Version` and is never stored.

An error is `application/problem+json` with `title`, `status` and `detail` in Dutch, without technical text. A request that does not fit gets 400, with the names of the fields to look at and never what was sent. For the errors of RegelHet (see the table below) the API answers 400 when it refused, 409 for a reused key, 503 when it gave no answer or was busy, also with computing for others, and 502 when the answer cannot be trusted. When a write fails, the answer also says whether something was recorded. The log names the kind of error and never its text, which can hold amounts.

`/api/v1/openapi.json` describes the API, with the major version in its server URL. The pre-commit hook `api-design-rules` checks it against the [API Design Rules](https://logius-standaarden.github.io/API-Design-Rules/), so `just check` and CI do. It uses `don-checker` of developer.overheid.nl at rules 2.2.0, both pinned in `frontend/package-lock.json`, and needs no network. `scripts/lint_api.py` lists the findings that are accepted, each with its reason.

### The budget

Every role reads these, and the level decides which fields someone sees:

| Path under `/api/v1/begrotingen/{jaar}` | What it gives |
| --- | --- |
| nothing | Budget, claimed, expected, available, shortfall and its reasons |
| `/claims` | The claims on the budget of the year |
| `/planning` | Budget lines, activities and totals of the planning |
| `/toekenningen` | The grants |
| `/prognose` | What is expected to be paid in the year |
| `/geschiedenis` | What was recorded about the claims and budget lines that were ever in the year. Without the grants, and not for who sees only totals. Without function lines it leaves out what was ever about a function, and who an expense is for |

`/api/v1/claims/{id}` gives one claim, with its year, the reasons for a shortfall and its payment periods. A claim that was withdrawn does not exist.

Next to an identifier an answer gives its typed text or name, so a screen needs no other call: `omschrijving` of a claim, grant or budget line, `toelichting` of a reason for a shortfall, `opdrachtnemer_naam` of a claim, and in the history `toelichting` of every reason. `backend/src/grip/names.py` adds them to what the reader may read. A text that any fact ever used for a function has the class `inzet`, also after a correction and wherever else it is used ([GDR 0031](gdr/0031-texts-and-names-in-an-answer.md)). People are not named. A removed text is missing.

A field that someone may not read is left out of the answer. It is not set to null. An amount that is there is always the whole amount: the server does not recalculate it from what that person does see. A table of which someone may read no row is empty. A null is a value that is not there, such as the end date of a structural grant. Amounts are whole cents, as RegelHet gave them.

Each request asks RegelHet for the whole overview of the year, which takes seconds for a large year, and then for all facts. Nothing is kept yet. When a fact is recorded between two requests, a total and its parts, such as the budget and its claims, can come from different moments.

### Following changes

`GET /gebeurtenissen` is a stream of server-sent events for whoever reads the budget ([GDR 0032](gdr/0032-a-signal-says-only-that-something-changed.md)). It gives a random `stand` at the start and another one when something was recorded, never what. Every 30 seconds it gives the same `stand` again, so whoever follows knows that the connection still works. After a connection that broke off, send the last one as `?stand=`: when it is an old one, the new one comes when it is the turn of that screen.

```bash
curl --no-buffer --cookie grip.cookies $api/gebeurtenissen
```

- Recording a fact gives a signal, and so does a change of a role that counts, waits, stopped or is gone. Something new that changes what a screen shows calls `regelhet.changed()`, after its commit.
- The signal stays within one server, and an import or a change by hand gives none.
- Screens get a signal three seconds apart. One server keeps 100 streams open, of which 10 for one person.
- A stream never ends by itself. Start a server with `--timeout-graceful-shutdown`, otherwise it waits for the open screens when it stops. With open screens it then logs `ERROR: Cancel 3 running task(s), timeout graceful shutdown exceeded`, at times with a `CancelledError`. That is expected.
- Over HTTP/1.1, as with `just serve`, six windows of one browser side by side take all its connections, and then nothing loads there any more. Close one, or use another browser.

### Recording

Only a `beheerder` records ([GDR 0027](gdr/0027-how-a-request-becomes-a-fact.md)). Every path takes a `POST` under `/api/v1`, and [the mandate register](#the-mandate-register) has paths of its own:

| Path | What it records |
| --- | --- |
| `/teksten` | A text that a fact refers to: `activiteit`, `begrotingsregel`, `bron`, `claim`, `functie`, `reden` or `toekenning` |
| `/toekenningen` | A grant, structural or incidental |
| `/begrotingsregels` | A budget line with its submitted amounts |
| `/begrotingsregels/{id}/wijzigingen`, `/correcties`, `/intrekkingen` | Other amounts, a typing error, or that it does not count |
| `/claims` | A claim |
| `/claims/{id}/grondslagen` | A promise, a quote or a letter |
| `/claims/{id}/addenda`, `/betaalperioden`, `/redenen` | An addendum, when it is paid, the reason for a shortfall |
| `/claims/{id}/wijzigingen`, `/correcties`, `/intrekkingen` | What really changed, a typing error, or that it does not count |
| `/claims/voorvertoning` | Nothing. It answers what a new claim would do to the budget ([GDR 0026](gdr/0026-what-a-new-claim-would-do.md)) and takes no key |

```bash
write() { curl --cookie grip.cookies --header "Idempotency-Key: $(uuidgen)" --json "$2" "$api$1"; }
write /teksten '{"soort": "claim", "inhoud": "Onderzoek naar iets verzonnens"}'
write /teksten '{"soort": "bron", "inhoud": "Offerte van 3 maart"}'
write /claims '{"claim": "<id>", "bron": "<id>", "soort": "opdracht", "begrotingsjaar": 2027, "schatting": 100000,
  "aanvrager": "<id>", "opdrachtnemer": "<id>", "budgethouder": "<id>", "begrotingsregel": null, "betaald_uit": null}'
```

- `GET /organisaties` gives the organisations that a fact can name, to every role. A contractor is one of them. Not every role sees which claims name it ([GDR 0031](gdr/0031-texts-and-names-in-an-answer.md)). The budget lines of a year are in its `/planning`.
- The answer to a write is the `id` that the fact has in the history. That is what goes in `verwijst_naar`.
- `onderdeel` says what a change or a correction is about, with the names of the history. It names everything again, so a field that can be empty has to be sent, as null.
- `backend/src/grip/recording/` holds the routes. A new one takes a `Recorder`, puts its checks inside `unless_sent_before` and gets tests in `backend/tests/test_recording.py`. One that takes another permission than `RECORD_BUDGET` takes a subclass of it, as in `mandates.py`.
- `backend/src/grip/refusals.py` has a Dutch sentence for every check in the regulations. A test fails when one is missing.

### The mandate register

Who may decide on which amount ([GDR 0036](gdr/0036-the-mandate-register.md)). Reading and recording it takes the permission `MANAGE_MANDATES`, which only a `beheerder` has. Under `/api/v1`:

| Path | What it does |
| --- | --- |
| `GET /mandaten` | Gives every mandate and who holds or held which function, also what does not hold today |
| `POST /mandaten` | Records the mandate of a function, with a `maximum` or null for none |
| `POST /functievervullingen` | Records that a person holds a function |
| `POST /mandaten/{id}/beeindigingen`, `/functievervullingen/{id}/beeindigingen` | Records the last day |
| `POST /mandaten/{id}/beeindigingen/intrekkingen`, `/functievervullingen/{id}/beeindigingen/intrekkingen` | Withdraws the last day that counts, so another one can be recorded. Takes the `laatste_dag` that the user saw, and answers 409 when there is none or another one |
| `POST /mandaten/{id}/intrekkingen`, `/functievervullingen/{id}/intrekkingen` | Withdraws all of it, because it was recorded in error |

```bash
write /teksten '{"soort": "functie", "inhoud": "Directeur"}'
write /mandaten '{"functie": "<id>", "organisatie": "<id>", "maximum": 5000000, "zelf_beslissen": false,
  "vanaf": "2027-01-01", "bron": "<id>"}'
write /functievervullingen '{"functie": "<id>", "persoon": "<id>", "vanaf": "2027-01-01", "bron": "<id>"}'
curl --cookie grip.cookies $api/mandaten
write /mandaten/<id>/beeindigingen '{"laatste_dag": "2027-12-31", "bron": "<id>"}'
```

- The `{id}` in a path is the `mandaat` or the `functievervulling` in the answer of `GET /mandaten`. It is the key that it was recorded with, and not the `id` in the answer to the `POST`, which is that of the fact.
- `functie_naam`, `organisatie_naam` and `persoon_naam` stand beside the identifiers. A name that was removed is null, and so is that of something Grip does not know.
- The history of a year holds nothing of the register, because it is not about a year. No route says who recorded a mandate and when.

### Writing together

A request starts as a draft in which several people write the explanation ([GDR 0035](gdr/0035-an-explanation-is-written-together.md)). That takes the permission `REQUEST_EXPENSE`, which a `beheerder` and `team` have.

| Path under `/api/v1` | What it does |
| --- | --- |
| `GET /concepten`, `GET /concepten/{id}` | The drafts of which no request was recorded, or one of them. Without the text. `vastgezet` means that the text is fixed and the request was not recorded: sending it again finishes it |
| `POST /concepten` | Begins one, with an `omschrijving`. The key becomes its `id` |
| `DELETE /concepten/{id}` | Throws one away that was not fixed |
| WebSocket `/concepten/{id}/document` | The text, as `toelichting` in a document of Yjs, in the format of y-websocket. `persoon` says for whom the page was opened, and someone else is refused |

- `backend/src/grip/drafts/` holds all of it. `document.py` is the only place that reads or changes a document. It runs in the processes of `workers.py`, which have the limits on time and memory. `rooms.py` stores what is typed and passes it on, and has the limits.
- macOS does not keep to a limit on memory, so `test_a_worker_has_a_limit_on_its_memory` only runs on Linux.
- Whatever records a request calls `drafts.fix(request, database, draft_id)` first, which gives the description and the identifier of the text for in the fact. When RegelHet refuses the request, call `drafts.release(request, draft_id)` in the same request. Call it for nothing else: after an unknown outcome the draft has to stay fixed.
- `drafts.sent` says of which fixed drafts a request was recorded. The claim alone is not enough, because the request is recorded after it.
- `drafts.start_again(request, draft_id)` moves the text to a new draft, when the identifier can never become a request any more.
- A draft and what is typed in it give no signal on `/gebeurtenissen`, because nothing was recorded.
- The server closes a WebSocket with 4000 and the status that the API would give, such as 4409 when the text was sent. The table is in the GDR.
- A proxy has to pass on `Host` as the browser sent it, because the server compares it with `Origin`.
- Start a server with `--ws-max-size 2097152`. Grip refuses a message of more than 1 MB, but uvicorn takes in 16 MB before that.
- `SharedText.vue` is the text on a screen. It takes the identifiers of the `draft`, so give it that as its `key` too, and of the `person` who is signed in. It tells with `fixed`, `gone` and `signed-out` that nobody types here any more. When `fixed` or `gone` comes with `true`, words can be missing: keep it on the screen, because they are only there. Wait for its `settled()` before the request is sent: `true` means that everything that was typed there is stored, or that the text is fixed.
- `sharedText.ts` holds the connection and the copy in the browser. In the tests `draftServer.ts` takes the place of the WebSocket. `App.vue` removes the copies when someone signs out, and those of others when someone signs in.
- With `just start` the screens reach the WebSocket through vite, which passes on `Host` as it is.
- `backend/tests/typist.py` is a browser tab for a test: it types, goes offline and comes back.

### Requests

Asking for an expense and deciding on it ([GDR 0037](gdr/0037-a-request-is-a-claim-that-someone-decides-on.md)). The `{id}` in a path is the `claim` in the answer, which is also the identifier of the draft.

| Path under `/api/v1` | What it does | Permission |
| --- | --- | --- |
| `GET /aanvragen` | The requests of every year that wait, were approved or were rejected. Whoever assigns or decides also gets who may decide today | `READ_BUDGET` |
| `GET /aanvragen/collegas` | Everyone with a role now, to choose who benefits | `REQUEST_EXPENSE` |
| `POST /aanvragen` | Sends a draft | `REQUEST_EXPENSE` |
| `POST /aanvragen/{id}/toewijzingen` | Chooses who decides | `RECORD_BUDGET` |
| `POST /aanvragen/{id}/goedkeuringen`, `/afwijzingen` | Decides | `DECIDE_REQUEST` |
| `POST /aanvragen/{id}/intrekkingen` | Takes it back, without a body. Only who asked, and only before the decision | `REQUEST_EXPENSE` |

```bash
write /aanvragen '{"concept": "<id>", "begrotingsjaar": 2027, "schatting": 10000, "opdrachtnemer": null,
  "begrotingsregel": null, "betaald_uit": null, "ten_gunste_van": null}'
write /aanvragen/<id>/toewijzingen '{"beslisser": "<id>"}'
write /aanvragen/<id>/goedkeuringen '{"mandaat": "<id>", "bedrag": 10000, "reden_tekst": null}'
write /aanvragen/<id>/afwijzingen '{"mandaat": "<id>", "reden_tekst": "Het kan volgend jaar"}'
write /aanvragen/<id>/intrekkingen null
```

- A decision that RegelHet refuses leaves no text of its reason behind. After an unknown outcome the text stays, because a fact can name it.
- What may be null still has to be sent. RegelHet takes a missing `ten_gunste_van` for nobody, and that person could then decide.
- `backend/src/grip/recording/requests.py` holds the writes and `backend/src/grip/requests.py` the reads. `backend/src/grip/access/requests.py` gives every field its data class.
- `DECIDE_REQUEST` is for every role. The mandate says who decides on what, and RegelHet checks it.
- Who may not read the amount gets a 400 for a decision, and so does whoever assigns the request to that person. Who takes back the request of someone else gets a 400 too. It is not a 403, because a screen takes that for a session that ended.
- `take_turn` in `recording/__init__.py` lets one person at a time change a request, and keeps a mandate from being withdrawn while someone decides with it. Whoever is second gets a 503 and can send the same request again.

## The tables

The database holds what can be changed: people, organisations, roles, texts and drafts ([GDR 0021](gdr/0021-people-organisations-and-texts.md) and [0035](gdr/0035-an-explanation-is-written-together.md)). A test refuses a column for an amount or a status, because those come from RegelHet.

- `backend/src/grip/db/models.py` describes the tables, `backend/src/grip/db/migrations/versions/` builds them. A test fails when the two differ. It does not compare the `CHECK` constraints, so test each of those.
- Write a migration by hand and start from the last one. `just start` runs them, and so does `just migrate`.
- `just alembic downgrade -1` undoes the last one. Its rows are gone then. `0007` refuses that when a function has or had a name, `0006` when an explanation was sent, `0005` when the old tables cannot say which roles there are or were ([GDR 0033](gdr/0033-every-giving-and-ending-of-a-role-is-a-fact.md)), and `0003` once the server has remembered its identifiers.
- Without `just`, alembic needs the same settings as the server: `GRIP_DATABASE_URL`, `GRIP_REGELHET_URL` and the four [names of the instance](#the-names-of-an-instance).
- The tests make a database of their own beside yours and remove it afterwards.
- RegelHet keeps its facts in the schema `regelhet` of the same database. Never read or write there: ask RegelHet. Only [an export and an import](#export-and-import) do.

## RegelHet

RegelHet is part of RegelRecht. Its server runs the regulations in `regelhet/`, keeps the facts and does the sums ([GDR 0012](gdr/0012-rules-live-in-regelrecht.md)). `regelhet/versie.env` pins the version ([GDR 0017](gdr/0017-regelrecht-is-pinned-to-a-commit.md)). The first start builds it, which takes about ten minutes.

- `regelhet/bron.yaml` lists what RegelHet loads. `regelhet/start.sh` adds the case and the cells with the names of the instance. RegelHet reads names only from files, so the script writes the few files that hold one to `/tmp` in the container. The folder itself stays read-only and the same for every instance.
- Set `competent_authority` in a regulation to a role, such as `{name: budgetontvanger, type: CATEGORY}`, never to an organisation. A regulation that needs the identifier of the instance reads `kenmerk_van_ontvanger` of `instantie`.
- `regelhet/rekenvoorbeelden/` holds the worked examples: Gherkin in Dutch, so an administrator can read them. `backend/tests/test_worked_examples*.py` play them over HTTP, one file per subject. Every rule gets one, with invented amounts.
- `backend/tests/test_withdrawals.py` generates histories in which facts are withdrawn, and checks that the rest counts the same. Add every new kind of fact to it.
- RegelHet loads a regulation only when another one that it runs reads from it. `just regelhet-check` does not complain about another one, and yet RegelHet refuses every fact of it with "no version in force". Article 15 of `budget` is there for that reason.
- `just regelhet-check` tells whether RegelHet can run them. RegelHet reads them when it starts, so run `just start` again after a change.
- The tests use a RegelHet of their own, with a database in memory, because they empty it. The tests of the import use a second one, with another database.
- Read amounts with `POST /api/formulier/systeem` on article 1 of `budget`. It records nothing, and submitting that article is refused. The answer is one object, `systeem.overzicht`.
- Ask what a new claim would do in the same way, on article 13 ([GDR 0026](gdr/0026-what-a-new-claim-would-do.md)). The answer is `systeem.voorvertoning`.
- Ask for the mandate register on article 16 ([GDR 0036](gdr/0036-the-mandate-register.md)). The answer is `systeem.mandaatregister`, for no year in particular.
- Ask for the requests on article 19 ([GDR 0037](gdr/0037-a-request-is-a-claim-that-someone-decides-on.md)). The answer is `systeem.aanvragen`, a list with those of every year.
- A step of a projection takes only a reference, never a fixed value or null. To empty a field, refer to a property of the state that no step ever fills.
- `$act.refers_to` holds the article, the fields and the outputs of the fact that a new one refers to, but not its kind. A name that it does not have is unknown, and a check on it lets the fact through. So compare the article first, because a fact of another regulation has none of the names. An output that you add is missing from every fact that was recorded before, so do not check on it. Article 11 of `claim_op_budget` checks on a field that only a claim has, and gives an error when that is unknown.
- A fact keeps the answer of every reduction that it read. So let that be a sum or one row, and not a list that grows with the claims.
- Never let a regulation store the identifier of another fact as text. RegelHet then takes its whole database for one of an older version, and answers 500 to everything.
- Treat null in the answer as an error, except in the columns that `MAY_BE_EMPTY` in `backend/src/grip/regelhet/client.py` lists.
- RegelHet reads every fact again for every field it fills, so keep the overview one field. It also runs an article again for every output another article asks, so let an article with long tables return one object. Read it once and keep the answer until the next fact or the next day.
- RegelHet keeps every comparison in memory until it has answered, also the ones that find nothing. So never compare every row of a list with every row of another list when `IN` is enough, and otherwise first make a list with only the rows and fields that can match. One year with 100 claims takes 225 MB when they are bare. It took 1.3 GB when each had a promise, a letter, an addendum and payment periods. That was before there were requests, which add about 45 MB, and was not measured again. The answer then takes up to three seconds. From there the memory grows with the square of the claims.
- Every RegelHet in a compose file has a limit, because one large budget otherwise takes the whole Podman machine down: 2 GB and two processors here, 512 MB and one processor in a preview. A RegelHet that needs more is killed in the middle of an answer. In each, `containers/regelhet-supervisor.sh` starts it again, any number of times, and what was recorded stays. A request that waited for it gets 503. A RegelHet that stops by itself within a minute is tried 5 times in half a minute, and then its container stops with the reason in `podman logs`. A restart policy of Podman cannot do both: its maximum counts every restart since the container was started by hand. After a restart of the Podman machine, run `just start` again. Give a RegelHet that you start in another way a limit too, with `podman run --memory 2g --memory-swap 2g --cpus 2`.
- The server asks RegelHet for one year, or for what a new claim would do, at a time, see [below](#from-the-server). That is for one server: two on one RegelHet can still have it killed, and so can a single year that is too large.
- RegelHet has no real sign-in and listens on 127.0.0.1 only. Never publish its port.
- Its clock stands still. Set it to today with `PUT /api/backoffice/klok` before you read or write ([GDR 0017](gdr/0017-regelrecht-is-pinned-to-a-commit.md)). The server does that itself and never sets it back. It stops when the clock is more than one day ahead, so after playing with a later day you have to set it back by hand.

### From the server

Only `backend/src/grip/regelhet/` talks to RegelHet ([GDR 0024](gdr/0024-one-client-for-regelhet.md)). The server has one client, for the address in `GRIP_REGELHET_URL`. Every route reads and records through it.

```python
regelhet = RegelHet(settings.regelhet_url, settings.instance_id, settings.granter_id)
claim = regelhet.record(person_id, key, "claim_op_budget#1#CLAIM", fields)
regelhet.record(person_id, other_key, "claim_op_budget#8#INTREKKING", origin, about=claim)
overview = readable_overview(person.access, regelhet.overview(2027))
```

- Make one `RegelHet` per server and share it. It keeps the sessions, sets the clock and records one fact at a time.
- `overview`, `preview_claim`, `mandates` and `requests` also go one at a time, because the first two take a large part of the memory of RegelHet. One waits at most 30 seconds. At most 8 compute or wait at once, and the next is refused right away. Each of those holds a thread and a database connection, so keep that number well below the 15 connections of the pool. A new question that computes a year goes through `_ask`, so it takes its turn too. Writes and reading the facts do not wait for it.
- A request that its sender gave up on keeps its place: it still waits, asks RegelHet and computes an answer that nobody reads. So reloading a screen over and over can fill the places for up to the 30 seconds that each may wait.
- The key is a UUID that comes with the request of the user, so that sending the same request again records nothing twice.
- `vastgelegd_door` is filled in for you, and `namens` in a fact about a grant. The other fields are yours, also `rol`.
- `regelhet.chronicle()` gives every fact of the instance, with amounts. Give it to nobody without a check on the access, see `history.py`.
- `regelhet.used_before(person_id, key)` tells whether something was recorded with a key. It records nothing.
- `RefusedError.rule` is the check of the regulation that failed, such as `claim_is_nieuw`, when RegelHet named one.
- It gives one of these errors, all of them a `RegelHetError`:

| Error | What happened | Recorded? | What to do |
| --- | --- | --- | --- |
| `RefusedError` | The regulation refuses the fact, it refers to an unknown one, or Grip does not know the regulation | No | Tell the user |
| `BusyError` | Others kept recording | No | Send it again with the same key |
| `OccupiedError` | Others kept RegelHet computing, so the question was not asked | Not by this request | Try again later. A write looks first whether its key was used, so sending it again gets the first answer |
| `KeyReusedError` | The key belongs to another fact or another person | Not this fact | Use a new key |
| `UnavailableError` | No answer, or RegelHet failed | Perhaps | Send it again with the same key |
| `UnexpectedAnswerError` | An answer that Grip cannot trust, such as an unknown amount | Yes when `recorded` has its identifier, otherwise perhaps | Look into it |

Never add up, subtract or round in the server, also not for a screen. `backend/tests/test_no_sums.py` looks for sums, and for `int()` and formats that round. It is a tripwire and does not find everything. It cannot know what is an amount, so a sum about something else, such as a moment, gets a line there.

### Recording facts

Send an `Idempotency-Key` with every write. Without it, a change that is sent again comes last and undoes a later one.

A fact is changed by a fact that refers to it ([GDR 0004](gdr/0004-facts-are-the-source.md)):

- `WIJZIGING`: it really changed, such as an amount that was raised.
- `CORRECTIE`: the fact held a typing error.
- `INTREKKING`: the fact never counted, or does not count any more. It cannot be withdrawn itself: record the fact again, a claim or an addendum with a new identifier.

A change and a correction name everything again, so an optional field that is left out becomes empty. The one recorded last counts, also when its own date is earlier. What they cannot change, such as the recipient of a grant or the kind of a claim, needs a withdrawal and a new fact.

A withdrawal takes away one fact, and with it what was added to that fact. A correction of a change comes in the place of that change, so it still counts when only the change is withdrawn: withdraw both to get back to what stood before.

Grants are facts of the granter, with `toekenning_budget`, over `/api/backoffice/beheer/vastleggingen`. Claims are facts of the instance, with `claim_op_budget`, over `/api/backoffice/vastleggingen` ([GDR 0018](gdr/0018-how-a-claim-counts.md) and [0020](gdr/0020-payment-periods-and-forecast.md)):

| Fact | Refers to | Can be changed by |
| --- | --- | --- |
| `1#CLAIM` | nothing | change, correction |
| `2#GRONDSLAG` promise, `3#GRONDSLAG` quote issued | the claim, and a promise only without a request that waits for a decision | change, correction |
| `4#GRONDSLAG` quote accepted, `5#GRONDSLAG` letter | the claim, without a request that waits for a decision | addendum, correction |
| `6#ADDENDUM` | the quote accepted or the letter | correction |
| `7#REDEN_TEKORT` | a claim that counts in the year with the shortfall | correction |
| `21#BETAALPERIODEN` | the claim | change, correction |
| `24#AANVRAAG` | an expense that is not claimed yet | nothing |
| `25#TOEWIJZING` | the claim, while its request waits for a decision | a new assignment |
| `26#GOEDKEURING` | the claim, while its request waits for a decision | nothing |
| `27#AFWIJZING` | the same, without a promise, an accepted quote or a letter | nothing |

A change or a correction of a claim may leave out the contractor or the budget holder only while the claim has none.

`8#INTREKKING` withdraws each of them except a rejection, and nothing else. A rejection takes the claim away in the same way as a withdrawal ([GDR 0037](gdr/0037-a-request-is-a-claim-that-someone-decides-on.md)). A withdrawn claim takes everything that refers to it along. Its identifier, like that of a withdrawn addendum, stays taken and is refused.

A fact never stores an unknown value. RegelHet lets a check on an unknown value pass, so the tests refuse such a fact.

The planning is also of the instance, with `planning_budget`, over the same path ([GDR 0019](gdr/0019-planning-and-totals.md)):

| Fact | Refers to | Can be changed by |
| --- | --- | --- |
| `1#BEGROTINGSREGEL` with the submitted amounts | nothing | correction |
| `2#WIJZIGING` with the current amounts and a reason | the line | correction, or a new change |

`3#INTREKKING` withdraws both and nothing else. The identifier of a withdrawn line stays taken. The change that was recorded last counts, and after a withdrawal the one before it. A change is added to the line, so withdrawing it takes its corrections along.

Who has which role is also a fact of the instance, with `roltoekenning`, over the same path ([GDR 0033](gdr/0033-every-giving-and-ending-of-a-role-is-a-fact.md)). `1#ROLTOEKENNING` refers to nothing and `2#ROLBEEINDIGING` to the first. Another role is another grant, so neither has a change, correction or withdrawal. Only `roles.py` records them.

The mandate register is of the instance too, with `mandaatregister`, over the same path ([GDR 0036](gdr/0036-the-mandate-register.md)):

| Fact | Refers to |
| --- | --- |
| `1#MANDAAT` of a function, with a maximum or null | nothing |
| `2#FUNCTIEVERVULLING`, a person in a function | nothing |
| `3#BEEINDIGING` with the last day | the mandate or the person in the function |

`4#INTREKKING` withdraws each of them. None has a change or a correction. An identifier stays taken after a withdrawal, and an end counts once: withdraw it to record another last day.

The regulation refuses an incomplete or impossible fact. RegelHet cannot refuse the following. The API does, and whoever records in another way has to check it too:

- A name, typed text or only spaces where an identifier belongs, also in `basis` and `rol`.
- An unknown recipient, source, person, role, contractor, activity, reason, explanation, function or organisation of a mandate. It does refuse a mandate or a person who may not decide on a request.
- An identifier with a slash, which no address of the API can read.
- A mandate that does not mention `maximum`. RegelHet records it as one without a limit, so the API has to demand the field, also when it is null. The same goes for `ten_gunste_van` in a request, because whoever that is may not decide, and for the contractor and the budget holder of a claim.
- The withdrawal of a mandate, or of a function that someone holds, that a decision relies on. The decision then names something that is not in the register any more.
- An end date before the first year of the grant.
- A budget line that is added after the plan was submitted, with a submitted amount, also when a correction brings that amount. It has to start at zero and get its amount with a change.
- A claim on a budget line that does not exist, or not in that year. RegelHet counts it as a claim without a line.
- A withdrawal of something that was withdrawn, or that hung under it. It changes nothing and takes up room.
- A budget line that leaves the year of a claim that is on it. The claim then counts as one without a line.
- More than 1000 claims, or other facts of one kind. The limit counts all years together, and what was withdrawn keeps its place. RegelHet accepts the fact and from then on answers nothing, for no year at all. A withdrawal does not repair that, so stop well before it. With more than 1000 withdrawals it still answers, but refuses every new claim or budget line. The API stops at 900, except for grants, which it cannot count. This holds for every kind that RegelHet keeps a row of: [GDR 0027](gdr/0027-how-a-request-becomes-a-fact.md), [GDR 0036](gdr/0036-the-mandate-register.md) and [GDR 0037](gdr/0037-a-request-is-a-claim-that-someone-decides-on.md) list them. Changes of a claim or of its parts, and all corrections, have no limit.
- Who is allowed to record or read. RegelHet gives every reader every amount, also of a function line. Never pass its answer on without `readable_overview`, see Access.

Nothing refuses these ([GDR 0027](gdr/0027-how-a-request-becomes-a-fact.md)):

- A second grant or claim with another identifier for the same promise.
- A change of a grant that was withdrawn. It is recorded and counts for nothing. The API has no route for it.
- A basis weaker than the one that counts. It is recorded and changes no amount.
- Payment periods that do not add up to the amount of the claim, or that overlap. The forecast shows what is not divided and what is divided too much, and shows no overlap.

A refusal comes back as an English technical text. The API gives a Dutch one and never shows or logs the text of RegelHet.

## Export and import

An export holds everything of an instance: all facts, with their numbers, and the rows of Grip ([GDR 0030](gdr/0030-an-export-holds-the-whole-instance.md)). It is also the backup. An import puts it into an empty instance, which then gives the same amounts and goes on with the next number.

```bash
just export ~/grip-export                      # makes the directory, with feiten.jsonl and rijen.jsonl
just import ~/grip-export <control number>     # into an empty instance, before its server starts
```

- The files hold every amount, name and text. Only you can open them. Keep them where you would keep the database, never in a repository, and not in a folder that is copied to somewhere else.
- The export prints a control number, which is that of `cat feiten.jsonl rijen.jsonl | shasum -a 256`. Keep it apart from the files. An import asks for it, because only that number shows that someone changed the files, for example who has which role. If you lost it, use `--zonder-controlegetal` in its place. Grip then warns and only notices a file that is damaged or cut off.
- An export can be made while the instance is used. Both files are from one moment.
- `just start` puts the people of the example in an empty database, so it is not empty after that. For an import, start with an empty database (see [Example data](#example-data)), then run `just import` and only then `just start`. The import starts the database and RegelHet itself, and makes the tables.
- An import loads everything or nothing. When it fails, you can run it again.
- An import into another version of RegelRecht or of the tables is refused and names the version of Grip that made the export. Check that one out, import there, and then update to the version you want. With the same tables and RegelRecht but another commit it only warns, because other regulations can give other amounts. It also warns when the export and the import are of the same commit with changes that were not committed, because those can differ.
- An import needs the `GRIP_INSTANCE_ID` and `GRIP_GRANTER_ID` of the instance that made the export, for Grip and for RegelHet, because every fact holds them. With others it is refused. The names may differ: the server takes them from its settings when it starts.
- Everyone signs in again after an import. A change of a role that waited is finished when the server starts, and is recorded once.
- Neither command prints anything of what is in the files. Of an error of the database you only see the kind, and an import that fails on a row does not put that row in the log of the database. A database that is set to log every statement with its parameters does log what is imported.
- When an export is killed with `kill -9`, a directory `.grip-export-...` can stay behind beside its place. It holds everything too, so remove it for good.

An export reads with an account of its own, from `GRIP_EXPORT_DATABASE_URL`, which can read what goes into an export and change nothing. `just export` makes it first, or gives it what it lacks after a change of the tables. `just export-account` does only that. The password of an account that exists stays as it is, unless you add `--nieuw-wachtwoord`. For another database than the one of `just start`, set `GRIP_EXPORT_DATABASE_URL` yourself, with a password of your own. It has to name the same database as `GRIP_DATABASE_URL`, written in the same way. Making the account and importing use the account in `GRIP_DATABASE_URL`, which has to own the tables of both Grip and RegelHet.

The code is in `scripts/export_import.py`. A new table or column of Grip comes along by itself. A new table of RegelHet stops the export until someone decides whether it belongs in it.

## Checks

`just setup` also installs a pre-push hook that checks every commit of every pushed ref. Run it again after a change to the check. A commit and a merge run the checks on secrets and real data, Ruff, ESLint and the lint of the design system. `just check` runs them over the whole repository, except for secrets: those are only scanned in what is staged, and by CI in every commit. `git cherry-pick`, `git rebase` and `git am` run no commit checks, the pre-push check still looks at their files.

 `just types` checks the types and `just test` runs the tests.

## Real data

Real budgets, people and contracts never enter this repository ([GDR 0013](gdr/0013-public-repository-fictional-data.md)). Keep real files outside the repository folder. No instance holds real data yet: [GDR 0017](gdr/0017-regelrecht-is-pinned-to-a-commit.md) says what has to be solved first.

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

### Checking a real budget

```bash
just laad-begroting ~/begroting.csv
```

It answers one question, whether the planning adds up to the budget, and prints nothing of the file, also not in an error. A wrong line is named by its number. It exits with 0 when it adds up, with 1 when it does not, and with 2 when it could not check.

The file goes into an instance of its own ([GDR 0029](gdr/0029-real-data-is-checked-in-a-throwaway-instance.md)): a database and a RegelHet in memory, without logs, listening on 127.0.0.1 only, with the server inside the command. All of it is removed afterwards. So you cannot look at the loaded budget on the screens. Asked to stop, such as with Ctrl-C, it says "Bezig met opruimen" and removes the instance first. If the command is killed with `kill -9`, remove what is left yourself: the two containers that `podman ps` shows as `grip-load-...` with `podman rm --force`, and then the two networks of that name in `podman network ls` with `podman network rm`. It builds the image of RegelHet when that is missing, and RegelHet may take 2 GB.

The file is UTF-8 with semicolons, as a spreadsheet saves CSV with Dutch settings. This one is invented:

```csv
soort;naam;activiteit;functie;jaar;bedrag;indicatief;einddatum
toekenning;Structureel budget;;;2027;900000;nee;
toekenning;Eenmalig budget;;;2027;100000;nee;2027-12-31
regel;Productleider;Bouwen;ja;2027;180000;;
regel;Ontwikkelaar;Bouwen;ja;2027;170000;;
regel;Hosting;Beheer;nee;2027;650000;;
```

- The first line is exactly as above.
- `soort` is `toekenning` (a grant) or `regel` (a budget line).
- `bedrag` is in euros, as `1250` or `1250,50`. No thousands separators, no currency sign and nothing below zero.
- A grant has `indicatief` `ja` or `nee`, and an `einddatum` such as `2027-12-31` when it is incidental. Its `activiteit` and `functie` are empty.
- A budget line has an `activiteit` and `functie` `ja` or `nee`. Its `indicatief` and `einddatum` are empty.
- More years of one grant or line are more lines with the same `naam`, and for a budget line the same `activiteit`.
- Every year with a grant or a budget line is checked, so a year of which one of the two is forgotten does not add up. An indicative amount does not count in the budget, so a year with only indicative grants and budget lines does not add up either.

## Checks in CI

Every pull request and every push to `beta` runs the commit checks, the checks on real data and secrets over every commit, the types, the tests and the build of the screens. The versions come from the lock files and `.nvmrc`. The version of gitleaks is written in both `.pre-commit-config.yaml` and the workflow, and the database image in both `compose.yml` and the workflow: change them together. RegelHet is built once per version and kept in the cache of GitHub Actions.

The workflow has no secrets and never runs on a self-hosted runner, so a pull request from a fork reaches no secrets and no machine of a maintainer.
