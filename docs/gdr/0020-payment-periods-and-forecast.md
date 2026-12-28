# GDR 0020: Payment periods and the forecast

- Status: accepted
- Date: 2026-12-27

## Context

A claim counts against the budget long before it is paid. A team also wants to know what will be paid in the year, and what is left of the budget then.

## Decision

A claim can have one table of payment periods. Each part has a first day, a last day and an amount, so a month, a quarter and any other period fit. A new table replaces the previous one as a whole.

A part counts in the year in which its period ends. The forecast of a budget year has:

- what is paid in the year of the claims on that budget, and what is left: the budget minus that amount
- what is paid of them in another year
- the claims without a period, apart
- what is not divided and what is divided too much, when the parts of a claim do not add up to its amount. These are two amounts, because one claim cannot make up for another
- what is paid in the year of claims on the budget of another year, apart

Payment periods never change what is claimed, expected or available.

## Consequences

- What is left in the forecast is not what is available. A claim without a period, or one that is paid in another year, is still part of what is left.
- When the amount of a claim changes, its periods stay as they are. The forecast shows the difference until someone records a new table.
- An expense that is paid from an assignment does not count in the forecast, as it does not count against the budget (GDR 0018).
- Periods may overlap, because two invoices can come in the same month.
- The forecast is what the team expects. It is not what was paid.
