# Development

## You need

[uv](https://docs.astral.sh/uv/), [just](https://just.systems/), Node 26 and Podman with a compose provider.

## Start

```bash
just setup   # once per clone: dependencies and the commit hooks
just start   # database, server and screens
```

The screens are on http://127.0.0.1:5610 and the server on http://127.0.0.1:8610. Set `GRIP_DB_PORT`, `GRIP_BACKEND_PORT` or `GRIP_FRONTEND_PORT` when a port is taken. `just stop` stops the database and keeps its data.

## Checks

`just setup` also installs a pre-push hook that checks every commit of every pushed ref. Run it again after a change to the check. A commit and a merge run the checks on secrets and real data, Ruff, ESLint and the lint of the design system. `just check` runs them over the whole repository, except for secrets: those are only scanned in what is staged, and by CI in every commit. `git cherry-pick`, `git rebase` and `git am` run no commit checks, the pre-push check still looks at their files.

 `just types` checks the types and `just test` runs the tests.

## Real data

Real budgets, people and contracts never enter this repository (GDR 0013). Keep real files outside the repository folder.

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

Every pull request and every push to `beta` runs the commit checks, the checks on real data and secrets over every commit, the types, the tests and the build of the screens. The versions come from the lock files and `.nvmrc`. The version of gitleaks is written in both `.pre-commit-config.yaml` and the workflow, and the database image in both `compose.yml` and the workflow: change them together.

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
