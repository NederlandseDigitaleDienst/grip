# Review of step 1

Step 1 is the budget of a year. This page says per criterion, in short words, what shows that it is met, or that it is not.

Checked on 29 December 2026, on the branch with the whole stack of step 1, the budget line of a claim and the help. Nothing of the stack above `beta` is merged yet.

## How it was checked

- `just check`, `just types` and `just test` passed on this machine: 1738 tests of server and scripts and 276 of the screens, with RegelHet built from the pinned commit.
- A walk in a browser through an example instance with a new database and invented data, as an administrator, a team member who sees only totals and a reader without function lines.
- axe-core 4.14.1 with the rules of WCAG 2.0 to 2.2, level A and AA, on signing in, overview, planning, forecast, people, the claim panel, the role panel and the help, at 375 pixels wide. The claim panel and the help also at 1280. It reported nothing, and no page scrolled sideways.
- The budget line in the claim form came after that walk. A claim recorded on a function line in that form showed no amount, contractor or description to a reader without function lines, and none to one who sees only totals. axe ran again on the claim panel and the help and reported nothing.
- CI finished green on every open pull request of the stack up to [number 38](https://github.com/NederlandseDigitaleDienst/grip/pull/38), which holds step 1 without the budget line of a claim and without the help. It confirms the lint with `nldd lint`, the search for real data and secrets, the types and tests of server and scripts with RegelHet built from the pinned commit, and the build and tests of the screens.
- The screens for a basis, for a change of the planning and for the history came after that. With all three `just check`, `just types` and `just test` passed: 1738 tests of server and scripts and 337 of the screens. In one earlier run a timing test of the stream in `test_live.py` failed, on a busy machine, and it passed when it ran again. The server did not change.
- A walk in a browser through an example instance with invented data: a promise and an assignment letter added to claims that existed, a change of a line over two years that did not record without a reason, and the history as an administrator, a team member who sees only totals and a reader without function lines. The two panels and the history were looked at 375 and 1280 pixels wide.
- axe-core 4.14.1 with the same rules on the panel for a basis, the panel for a change of the planning and the history reported nothing, and none of them scrolled sideways at 375.
- CI has not run on the budget line of a claim, on the help or on these three screens: none of them was pushed when this was checked. CI runs no axe and no walk in a browser.
- The whole stack was then moved onto the change that takes the names of organisations out of the code and the regulations ([GDR 0034](../gdr/0034-regulations-name-roles.md)). The numbers of tests above are from after that. The walks, axe and CI are from before it.
- The history gives the text of a reason since then. `just check`, `just types` and `just test` passed again: 1759 tests of server and scripts and 337 of the screens. In a new walk one reason was used for a function line and for another line. An administrator saw it at both, a reader without function lines saw the change of the other line without it, and who sees only totals got 403. The history did not scroll sideways at 375 pixels. axe did not run again.

## Summary

| Verdict | Criteria |
| --- | --- |
| Met | budget and grants, change of the planning, expected becomes claimed, promise and assignment, forecast, live refresh, amounts from RegelHet, worked examples, shortfall with a reason, export |
| Met with a limit that needs the owner | sums and tracing, what a team member may see, design system and accessibility, documentation |
| Needs the owner | planning against the real budget, finding the answer without help, the preview over Tailscale |

## Per criterion

### Sums and tracing

Met for who reads amounts. On the overview the three added up to the budget, and the rows under "Geclaimd" and "Voorzien" added up to their totals. Choosing a total goes to its claims. Worked examples in `claims.feature` and `budget.feature`, and `App.test.ts`.

Limit: who sees only totals gets the budget and the list of claims, and nothing claimed, expected or available, as soon as one claim may be about a function ([GDR 0023](../gdr/0023-roles-data-classes-and-permissions.md)). In the example data that is so.

### Budget and grants

Met. The overview lists the grants under the budget and says what lapses after the year. Worked examples in `budget.feature`.

### Expected becomes claimed

Met. On the overview the administrator chooses an expected claim and adds its basis, with its own amount, and available moves by the difference. Worked example in `claims.feature`, and `BasisSheet.test.ts`. The screen offers only a basis that is heavier than the one that counts. The API takes any.

### Forecast

Met. `betaalperioden.feature`. The screen "Prognose" showed the claims without a period in their own list.

### Planning against the budget

Met for invented data: the screen "Planning" showed no difference between the budget and what is planned. Worked examples in `planning.feature`.

**Needs the owner:** the check against the real budget, with `just laad-begroting <path>` on a file outside the repository. Only the tests of that command were run, with invented files.

Not on a screen: amounts per activity. Activities have no names yet, and only the function lines are added up per activity.

### Change of the planning

Met. On the planning "Regel wijzigen" asks for the new amount of each year of the line, a reason and a source, and does not record without the reason. "Geschiedenis" shows the change with its reason, amounts, day and who recorded it. A reason that was ever used for a function is only for who sees function lines ([GDR 0031](../gdr/0031-texts-and-names-in-an-answer.md)). `LineSheet.test.ts`, `HistoryScreen.test.ts` and `test_names.py`.

### What a team member may see

Met for "Alleen totalen", with the two limits below: `test_budgets.py`, `test_access_overview.py` and `test_access.py`, and in the walk that person got no claimed amounts and 403 on the history.

**Needs the owner:** accept or reject these two limits of "Alleen totalen".

- A claim without a budget line counts as not about a function, unless it is an expense paid from an assignment on a function line, so its amount and contractor can show. The claim form asks for a line or an explicit "Geen begrotingsregel", so whoever records makes that choice, and nothing checks it. The API accepts a claim without a line.
- A total of two function lines lets a colleague in one of the two functions work out what the other costs ([GDR 0019](../gdr/0019-planning-and-totals.md)).

For "Alles behalve functieregels" the total "Geclaimd" minus the visible claims gives the amount of the claim on a function line, and in the walk it did. [GDR 0023](../gdr/0023-roles-data-classes-and-permissions.md) accepts this.

### Design system and accessibility

Met for what is automated: `nldd lint` with the rule group `pure` reports nothing, and axe reported nothing (see above). axe is not part of the repository or CI. Nobody has checked with a keyboard or a screen reader by hand.

### Finding the answer without help

**Needs the owner:** a test with such a person. It was not done. See also the limit for "Alleen totalen" above: that person does not get the answer.

### Live refresh

Met. In the walk the overview of a second person changed after a claim of the first. `test_live.py` and `live.test.ts`.

### Documentation

Met for what is on the screens: the help behind "Hulp" (`frontend/src/help/`), and [GDR 0001](../gdr/0001-python-fastapi-and-vue.md) to [0034](../gdr/0034-regulations-name-roles.md). There is one help for all roles, because there is one app.

Limit: what an administrator can only do through the API, such as recording a grant, is described for developers in [development](../development.md) and not in the help. Screens for a grant and for a new budget line came after this check.

### Amounts from RegelRecht

Met. `test_no_sums.py`, `test_no_column_can_hold_an_amount_or_a_status` in `test_tables.py`, `test_every_amount_of_an_answer_is_the_one_of_regelhet` in `test_budgets.py`, and screen tests that show amounts which do not add up as they came. `test_no_sums.py` reads only the server and the scripts, not the screens. No check looks for sums in the screens as a whole.

### Worked examples

Met, on this machine (`just test`) and in CI up to pull request 38. No later commit changes a worked example or the server.

### Promise and assignment

Met. A claim with a promise shows "Opdracht volgt nog" on the overview, and the administrator adds the assignment letter to it there. The amount of the letter then counts once. Worked examples in `claims.feature`, and `BasisSheet.test.ts`.

### Shortfall with a reason

Met. On the screen the preview announced the shortfall, the claim was recorded with its reason, and the overview showed both. Worked examples in `claims.feature`. When a basis that is added leaves a shortfall without a reason, its panel asks for one. No screen adds a reason to a claim at another moment.

### Export

Met. `test_an_import_gives_the_same_rows_numbers_and_answers` in `test_export_import.py`, part of `just test`. `just export` and `just import` also ran by hand, from one example instance into an empty one.

### A look by the owner

**Needs the owner.** A preview of the stack without the budget line of a claim and without the help runs and answers on this machine, and `just preview-list` gives a Tailscale address for it. It was not opened over Tailscale.
