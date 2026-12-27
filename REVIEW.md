# Review guidelines

Review the change, not the description of it. Report findings in the pull request, most serious first, each with the file, the line and a concrete way it goes wrong.

## Always check

- **Real data and secrets.** No real amounts, names, email addresses of people, local paths or internal host names, in files, fixtures, commit messages or the pull request text.
- **Access.** Every new route requires a permission. Every new field has a data class and a test that it does not leak, also not through a total, a difference or the history.
- **Money.** Whole cents. No amount is stored or recalculated outside RegelRecht. Every calculation rule has a worked example.
- **Facts.** Nothing changes state other than a fact. No names or typed text in a fact.
- **Scope.** One subject. High-risk work is not mixed with other work. No unrelated changes.
- **Tests.** No test is skipped, deleted or weakened. A new behaviour has a test that fails without it.
- **Decisions.** The code still matches the GDRs. A new binding choice has a GDR.
- **Screens.** Components and tokens of the NLDD Design System, keyboard use, one main action per screen, plain Dutch.
- **Documentation.** Updated in the same pull request.

## Do not report

- What the checks in CI already enforce, such as formatting.
- Preferences without a concrete consequence.
