# GDR 0021: The tables for people, organisations, roles and texts

- Status: accepted
- Date: 2026-12-27

## Context

Facts hold identifiers only (GDR 0005), so the names and texts behind them need a place. Amounts and state come from RegelHet (GDR 0012). A copy of them in our own tables would drift apart.

## Decision

Grip has six tables: `persoon`, `inlogmiddel`, `organisatie`, `organisatie_kenmerk`, `roltoekenning` and `tekst`. A column holds an identifier, a text or a moment. There is no column for an amount, a number, JSON or a status, and a test guards that.

- Every person, organisation and text has a random identifier (UUID) that never changes. A fact holds that identifier.
- A sign-in method is the party that vouches for the person and the identifier that party uses. One person can have several.
- An organisation has every identifier it has elsewhere: TOOI, chamber of commerce number and OIN. An identifier belongs to one organisation. A programme or team without one falls under an organisation that has one.
- A person has one role at a time, on behalf of one organisation. A new role ends the previous one, and the previous one stays with its dates.
- A name of a person or a text is removed by making it empty. The row stays, because facts refer to it.

The names of tables and columns are Dutch, like the fields of RegelHet and the API. The code is English (GDR 0008).

## Consequences

- There is no column for a citizen service number. The identifiers of an organisation have a checked shape that it does not fit.
- Whoever needs an amount or a state asks RegelHet.
- An email address is not stored. It comes when something needs it.
- RegelHet and Grip use one database and one account for now, each in its own schema. Before there is real data, Grip gets an account that cannot read the schema of RegelHet.
