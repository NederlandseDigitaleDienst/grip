# GDR 0029: A real budget is checked in a throwaway instance

- Status: accepted
- Date: 2026-12-28

## Context

Whether the planning of a real budget adds up has to be checked, and only RegelHet does that sum (GDR 0012). A fact is never erased (GDR 0004), RegelHet has no real sign-in (GDR 0017), and a development instance holds example data that would be counted along.

## Decision

A real file is loaded into an instance that exists only while it is checked. Its database and the facts of RegelHet are in memory, its containers keep no log, its ports are on 127.0.0.1 and the server runs inside the command, so its API listens nowhere. All of it is removed afterwards.

The command says only whether the planning adds up to the budget, in every year that has a grant or a budget line. It never prints an amount, a name or a line of the file, also not in an error. It refuses a file that is inside the repository.

## Consequences

- A loaded budget cannot be looked at on the screens. That waits until an instance may hold real data (GDR 0017).
- What is wrong in a file is named by the number of its line, so the one who has the file looks it up.
- Anyone with an account on the same machine could reach the database and RegelHet while the command runs.
- The command records through the public API, as the invented administrator of an example (GDR 0022), so it has no write path of its own.
