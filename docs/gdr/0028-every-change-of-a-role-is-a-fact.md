# GDR 0028: Every change of a role is a fact, and access reads the table

- Status: superseded by GDR 0033
- Date: 2026-12-28

## Context

Every action is recorded as a fact (GDR 0004), and a role was only a row in `roltoekenning`. Access has to be decided for every request, also when RegelHet does not answer, so it keeps reading that table (GDR 0023). Then the two can drift apart, because no transaction covers both the database and RegelHet.

## Decision

Giving a role records a fact of the regulation `roltoekenning` among the facts of the instance (GDR 0034). It holds the identifiers of the role grant, the person, the organisation and who gave it, with the role and the day. It holds no name.

A change takes three steps, and one change at a time takes them, over all servers:

1. The server checks the change and keeps it in a new table `rolwijziging`, as decided.
2. RegelHet records the fact. The key is `roltoekenning:` with the identifier of the change. RegelHet has one set of keys for all facts and the API accepts only a UUID, so nobody can take this key first.
3. In one transaction the server checks that who gave the role still has the role to do so and that a `beheerder` who can sign in is left, and the row in `rolwijziging` becomes the row in `roltoekenning`. Only now the role counts.

What stops halfway leaves its row in `rolwijziging`. The next change of a role, a restart or a repair first checks the same two things, sends the same fact again with the same key and then takes step 3. Until then no other role changes.

When RegelHet refuses a fact, who asked for the change hears that the role was not given, or that the difference is still there when the person has that role already. A change that waited has nobody to tell. When that one is refused, when who gave it has lost the role or when nobody would be left who can give one, it stays in `rolwijziging` as stopped. It no longer holds up other changes, and it goes when the person gets a role again.

A change waits at most ten seconds for the ones before it, and then the server answers 503. At most five requests of one server take or wait for a turn, and the next one gets 503 at once. Each of the five holds one connection to the database beside the fifteen that a server keeps for all requests.

A role that Grip gave itself is recorded in the name of Grip: that of the invented people of an example, and that of a first administrator who was put in the table. The server does so when it starts, and before every change of a role. When RegelHet refuses one, only that row stays a difference.

The last fact of a person says which role that person has. So only a role that counts now is recorded afterwards, and never one that ended.

A `beheerder` sees where the two disagree:

| Difference | What it means | What repairs it |
| --- | --- | --- |
| `staat_klaar` | Decided, and not finished | Grip, by finishing it |
| `gestopt` | Decided, and Grip does not finish it | A `beheerder` who gives the person the right role |
| `niet_vastgelegd` | Counts by the table, without a fact | Grip when it gave the role itself, otherwise a `beheerder` who names it. The fact says who gave the role and who recorded it |
| `telt_niet` | Recorded, and the table says something else | A `beheerder` who gives the person the right role. Grip does not choose |

The fact changes nothing in the budget. No reduction reads it, so RegelHet keeps no row of it and its limit of a thousand rows does not apply.

## Consequences

- Without RegelHet nobody gets or loses a role, also not when that is urgent. Someone with access to the database can still end a session or a role by hand. The latter shows as `telt_niet`. Look at `rolwijziging` too: a change that waits there still gives its role later. It stops by itself only when who gave it lost the role or when nobody would be left who can give one, so otherwise delete the row.
- Between step 2 and 3 the fact is there and the role does not count yet. When a server stops exactly there, that lasts until one of the three moments above. For someone who loses a role, it means that the old one counts until then.
- Nothing compares the two by itself and nobody gets a message. A difference shows to whoever asks for it.
- The comparison covers who has which role now. It does not see that a row of an earlier role has no fact, or that such a row, a day or who gave a role was changed by hand.
- Every request that changes or compares roles reads all facts of the instance, also those about the budget. That takes longer as they grow in number, and it happens in turns. An unknown person or organisation never needs RegelHet.
- One request can finish a waiting change and then fail on its own. So after a failure the server looks at the table once more, and the answer only speaks of the role that was asked for.
- Giving someone the role that person has already is also how a `beheerder` repairs a difference. So when that fails, the answer is 503 as long as the person has a change that waits or stopped, or a difference. Without any of these it is 200, also without RegelHet. One gap is left: when RegelHet does not answer, nobody can see `niet_vastgelegd` or `telt_niet`, so then the 200 says that the role counts and not that the two agree.
- Someone who gives more than five roles at the same moment has to send some of them again. In return, role requests never take more than ten of the forty places of a server: five for a turn, and five that got none and only read the facts.
- A server uses at most twenty connections. PostgreSQL allows a hundred by default, so count them, with those of RegelHet when it uses the same PostgreSQL, before running more servers of one instance.
- Whoever can write in the database can still give a role. When such a row says that Grip gave it, Grip records it as its own.
- An example starts without RegelHet too. Its roles are then recorded at the first change of a role, a restart or a repair. In a preview RegelHet can start later than the server, so this happens there.
- Roles from before this decision that a person gave show as `niet_vastgelegd` when they still count. Those that ended have no fact and get none.
- Role facts make RegelHet use a little more memory. With 60 claims in one year, 2000 of them raised the peak of an overview from 77 to 89 MB, and its time from 0.13 to 0.33 seconds.
- A role can only be replaced. Taking one away without another one has no route yet, and needs a kind of fact of its own.
- The regulation of the budget refers to that of the roles in an article that nobody asks. RegelHet loads only regulations that another one reads from.
