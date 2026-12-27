# GDR 0002: Every instance is deployed on its own, on the same code

- Status: accepted
- Date: 2026-12-24

## Context

Several teams will use Grip, and each decides what it shares. Splitting what is shared later, in a database or in a server, touches every table, query and permission.

## Decision

An instance is one administration with its own people and administrator. It is deployed on its own: its own server, database, keys and RegelHet, the server from RegelRecht that runs our regulations. All instances run the same code.

## Consequences

- An instance is the workplace of a team. The organisation responsible for it is recorded separately, as a fact with a date, so a reorganisation is a new fact.
- No running server or database serves more than one instance, so the code never has to tell instances apart within one deployment.
- Deploying, updating and backing up happen per instance.
- Nothing is shared between instances unless the owner of the data allows it.
- Every object gets a stable address made of the identifier of the instance and that of the object. Host names come from configuration.
