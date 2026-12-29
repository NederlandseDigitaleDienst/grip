# Instructions for coding assistants

Grip is the administration of a government team: its budget and what is left of it, the decisions behind it, who may see and do what, and what is shared with others. Every action that changes the administration is recorded as a fact (GDR 0004). It is being built from scratch and the repository is public.

Read [docs/gdr/](docs/gdr/README.md) before you change anything, and [docs/later.md](docs/later.md) before you add something that was postponed.

## Never

- Commit real data or secrets: no real budgets, decisions or documents. Example data is invented. History is public, so removing it later does not help.
- Name a real person, anywhere. The only real organisations that may be named are MOZa, BZK, NLDD, ODI, Digi Gilde, Logius and KVK. Ask before adding another. Give a new invented person a first name and their role as surname, such as Jan Teamlid.
- Put a rule, a flow or a sum in application code, or store a derived amount. They live in RegelRecht (GDR 0012).
- Change the administration without recording a fact, or put a name or typed text in a fact (GDR 0004 and 0005).
- Skip, disable or weaken a test or a check to get a green build.
- Run a GitHub runner on a developer machine, or run code from a fork without reading it first.

## Always

- One subject per pull request, targeting `beta`. High-risk work is never mixed with other work.
- Logical commits. A commit that only revises an earlier commit of the same pull request is squashed into it.
- Update the documentation in the same pull request as the change.
- A choice that binds others gets a [GDR](docs/gdr/README.md).
- Use the components and tokens of the NLDD Design System. Write own CSS only where a component is missing, and report the gap to a maintainer, who decides what is proposed upstream.
- Before you propose an issue, look for an existing one. Reproduce a bug first, and rule out your own setup and a wrong expectation. Write in Dutch along the questions of the [issue forms](.github/ISSUE_TEMPLATE/), and show the text to the person you work for before you post it.
- An issue is public, so it holds invented data only. A vulnerability, real data or a secret is reported privately, see [SECURITY.md](SECURITY.md).

## Language

- Code, comments, commits and developer documentation: English.
- Titles and descriptions of pull requests: Dutch.
- Everything users see, including API paths and fields: Dutch (GDR 0008).
- Plain language. No em or en dashes and no semicolons in prose.
- Words of the build, such as fact, chronicle, cell and regulation, never appear on a screen.

## Risk classes

Every pull request names its class. The highest class that applies counts.

| Class | What falls in it | Builds | Reviews, in a fresh session |
| --- | --- | --- | --- |
| Red (high) | Regulations and their worked examples, the pinned RegelRecht version, access and data classes, migrations, signing in, sharing between instances, mandates | Opus, high effort | `high-risk-reviewer`, then a person |
| Orange (medium) | Screens, texts, the shape of the API, build and CI | Opus plans, Sonnet builds, medium effort | `reviewer` |
| Green (low) | Documentation, tests, dependencies | Sonnet, medium effort | `reviewer`, and the checks in CI once they exist |

A person reviews every pull request before it is merged. For red they read the core of the change, for orange they walk through the preview, for green they skim it.

The reviewer gets the diff and the documentation, not the reasoning of the builder. [REVIEW.md](REVIEW.md) says what a reviewer looks for.
