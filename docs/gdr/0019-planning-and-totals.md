# GDR 0019: The planning, and what a total may show

- Status: accepted
- Date: 2026-12-27

## Context

The planning divides the budget over budget lines. A team wants to see what it submitted next to what holds now. A function line can show what one colleague costs, and an administrator can set that someone sees only totals.

## Decision

A budget line belongs to one activity, is a function line or not, and has a submitted amount per year. A change replaces the current amounts and always names a reason. The submitted amounts stay as they were.

An identifier of a budget line is used once. That of a withdrawn line stays taken, so its changes and its claims cannot move to another line.

Someone who sees only totals gets the function lines added up per activity, never one by one. RegelHet merges activities with fewer than two function lines, so that no total holds the amount of one line:

- When these activities have two or more function lines together, they become one total.
- When they do not, all activities become one total.
- With one function line in the whole year, there is no total at all.

A function line below a tenth of the largest one of the year does not count as a line, because it would hardly hide the other. Its amount is still in the total.

## Consequences

- A line that is added later has a submitted amount of zero and gets its amount with a change, so it has a reason too. A line that ends gets a change to zero.
- The planning does not limit what can be claimed. The budget does (GDR 0015).
- A claim that names no line of its year is counted apart.
- RegelHet returns the lines and the totals in one answer. The server of Grip leaves out what a reader may not see. Someone who sees only totals does not get:
  - the function lines
  - the amounts per activity, the submitted amounts and the differences with them
  - the planned amount and the difference with the budget, when RegelHet says there is no total
  - the budget line of a claim, when that is a function line
  - the contractor and the amounts of such a claim. The row of the claim itself tells who costs what, also without its budget line
- Data classes for these fields, and the test that they do not leak, come with the pull request that builds access. Until then every reader sees everything.
- A total of two lines still tells one of the two colleagues what the other costs, and a total before and after a change tells how much changed. Grip accepts the first. Who sees only totals gets the totals of today and no history.
