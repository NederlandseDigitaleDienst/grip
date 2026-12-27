# GDR 0017: RegelRecht is pinned to a commit and built by us

- Status: accepted
- Date: 2026-12-27

## Context

Our regulations use schema v0.10.0 of RegelRecht. No release of its engine supports that schema yet, only the main branch does. That branch changes every day.

## Decision

Grip runs the RegelHet server of one commit of RegelRecht, without changes. The commit is in `regelhet/versie.env`. We build the server ourselves from that commit and run it without its screens, with its facts in the PostgreSQL database of the instance.

## Consequences

- A new version is a pull request of its own. It changes the commit and runs all worked examples again.
- We switch to a release as soon as one supports our schema.
- Building takes about ten minutes the first time on every machine. We publish no image.
- RegelHet is a test server, so it never gets a public address. Real data waits until these three are solved:
  - It only has a test sign-in. Whoever reaches it can act as anyone.
  - Its clock stands still until someone sets it over HTTP, and the day decides which facts count and which rules apply. The server of Grip sets the clock to today before every write and every read. A fact recorded on a wrong later day blocks recording until that day.
  - One request empties all facts. The chronicle is only as safe as the access to the server and the backup of the database.
- RegelHet computes amounts for a form only. Our overview is therefore a form, and a rule in our regulations makes RegelHet refuse to submit it, because a submission would store derived amounts.
- The facts are in the schema `regelhet` of the database. The code of Grip never writes there.
