# Development

## You need

[uv](https://docs.astral.sh/uv/), [just](https://just.systems/), Node 26 and Podman with a compose provider.

## Start

```bash
just setup   # once per clone: dependencies and the commit hooks
just start   # database, RegelHet, server and screens
```

The screens are on http://127.0.0.1:5610 and the server on http://127.0.0.1:8610. RegelHet is the server from RegelRecht that runs our regulations, see [below](#regelhet). Set `GRIP_DB_PORT`, `GRIP_BACKEND_PORT`, `GRIP_FRONTEND_PORT`, `GRIP_REGELHET_PORT` or `GRIP_REGELHET_TEST_PORT` when a port is taken. `just stop` stops the database and RegelHet and keeps the data.

## RegelHet

RegelHet is part of RegelRecht. Its server runs the regulations in `regelhet/`, keeps the facts and does the sums (GDR 0012). `regelhet/versie.env` pins the version (GDR 0017). The first start builds it, which takes about ten minutes.

- `regelhet/bron.yaml` lists what RegelHet loads: the case, the cells and the regulations.
- `regelhet/rekenvoorbeelden/` holds the worked examples: Gherkin in Dutch, so an administrator can read them. `backend/tests/test_worked_examples.py` plays them over HTTP. Every rule gets one, with invented amounts.
- `just regelhet-check` tells whether RegelHet can run them. RegelHet reads them when it starts, so run `just start` again after a change.
- The tests use a RegelHet of their own, with a database in memory, because they empty it.
- Read amounts with `POST /api/formulier/systeem` on article 1 of `budget_moza`. It records nothing, and submitting that article is refused. Treat null in the answer as an error.
- RegelHet has no real sign-in and listens on 127.0.0.1 only. Never publish its port.
- Its clock stands still. Set it to today with `PUT /api/backoffice/klok` before you read or write (GDR 0017).

### Recording facts

Send an `Idempotency-Key` with every write. Without it, a change that is sent again comes last and undoes a later one.

A grant is changed by a fact that refers to it (GDR 0004):

- `WIJZIGING`: the amount really changed, such as when the letter follows the promise.
- `CORRECTIE`: the fact held a typing error.
- `INTREKKING`: the grant, change or correction never counted. It cannot be withdrawn itself: record the grant again.

A change and a correction name all years again. The one recorded last counts, also when its own date is earlier. The kind and the recipient stay as they were: withdraw the grant and record a new one to change those.

The regulation refuses an incomplete or impossible fact. RegelHet cannot refuse these, so the server of Grip has to check them before it records:

- A name, typed text or only spaces where an identifier belongs, also in `basis` and `rol`.
- An unknown recipient, source, person or role.
- A second grant with another identifier for the same promise.
- A change of a grant that was withdrawn. It is recorded and counts for nothing.
- An end date before the first year of the grant.
- Who is allowed to record or read. Whoever signs in as a reader sees every amount, until access per data class is built.

A refusal comes back as an English technical text. The server of Grip gives the user a Dutch one.

## Checks

`just setup` also installs a pre-push hook that checks every commit of every pushed ref. Run it again after a change to the check. A commit and a merge run the checks on secrets and real data, Ruff, ESLint and the lint of the design system. `just check` runs them over the whole repository, except for secrets: those are only scanned in what is staged, and by CI in every commit. `git cherry-pick`, `git rebase` and `git am` run no commit checks, the pre-push check still looks at their files.

 `just types` checks the types and `just test` runs the tests.

## Real data

Real budgets, people and contracts never enter this repository (GDR 0013). Keep real files outside the repository folder. No instance holds real data yet: GDR 0017 says what has to be solved first.

Invented example data belongs in the tests and in the worked examples in `regelhet/rekenvoorbeelden/`. The other files in `regelhet/` are configuration and hold no data: the facts are in the database.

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
