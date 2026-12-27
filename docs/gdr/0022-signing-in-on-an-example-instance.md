# GDR 0022: Signing in as an invented person, only on an example instance

- Status: accepted
- Date: 2026-12-27

## Context

Every screen has to be seen as every role before there is a real sign-in. A way in without a password must never exist where real people work.

## Decision

An instance is an example only when its configuration says so. An example has invented people, one for each role, and anyone who reaches it can sign in as each of them. Elsewhere the routes for that do not exist. Reading who is signed in and signing out work the same on every instance.

An example does not start on a database with any person, organisation or way to sign in that it did not make itself. That also covers people who were entered and have not signed in yet. An instance that is not an example refuses a session of an invented person, also one that was started earlier.

A session is a row in the database. The cookie holds a random value and the row holds only its hash. A session ends after twelve hours or when the person signs out. The role is read again for every request, so a changed role counts at once.

## Consequences

- Who is signed in is separate from how someone signs in. Real sign-in adds a sign-in method and leaves the rest as it is.
- What only an example has is in one package, `backend/src/grip/example_instance/`. Signing out and reading who is signed in are outside it.
- The cookie is sent over https only, is not readable by a script and is not sent along from another site. Only an example can do without https, for development.
- No browser or proxy keeps an answer of the API, because it depends on who asks.
- The proxy of the previews lets exactly this cookie through, as GDR 0016 asks.
- The people of an example have a fixed identifier, so a link or a test can name them.
