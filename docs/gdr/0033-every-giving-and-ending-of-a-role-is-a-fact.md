# GDR 0033: Every giving and ending of a role is a fact, and access reads the table

- Status: accepted
- Date: 2026-12-29

## Context

GDR 0028 records every change of a role as a fact, with access reading the table `roltoekenning`. It counts on one role per person: a new role comes in the place of the previous one, and the last fact says which role someone has. With several roles at a time (GDR 0023) neither holds, and a role has to end without another one.

## Decision

This GDR replaces GDR 0028. What stays the same is written here again.

It also replaces one point of GDR 0025, the one about who reads the history. The level decides that (GDR 0023). Who sees only totals does not read it: what was recorded, next to the totals of today, shows what one claim changed (GDR 0019).

### The grant and its facts

A grant gives one person one role with one level, on behalf of one organisation. Giving it and ending it are two facts of the regulation `roltoekenning` among the facts of the instance:

| Fact | What it holds | Key |
| --- | --- | --- |
| `1#ROLTOEKENNING` | The identifiers of the grant, the person, the organisation and who gave it, with the role, the level and the day | `roltoekenning:` with the identifier of the grant |
| `2#ROLBEEINDIGING`, which refers to the first | Who ended it and the day | `rolbeeindiging:` with the identifier of the grant |

Neither holds a name. RegelHet has one set of keys for all facts and the API accepts only a UUID, so nobody can take these keys first.

A person has the same role on behalf of the same organisation once at a time. Giving it with another level is refused until the first one ends. With both, the widest level would count, and that can be the opposite of what was meant.

A fact names the role and organisation of the grant that gives its author the permission. When several do, that is the one that was given first, and the lowest identifier when they were given at the same moment. So the same person gets the same answer until a role ends. A request that is sent again after that still gets its first answer (GDR 0027): the server then also tries it with the other roles that the person ever had. That records nothing, because its key is taken.

### A change takes three steps

One change at a time takes them, over all servers:

1. The server checks the change and keeps it in the table `rolwijziging`, as decided.
2. RegelHet records the fact.
3. In one transaction the server checks that who decided it still has the role that allowed it and that a `beheerder` who can sign in is left, counted over all grants. Then the grant starts or ends in `roltoekenning`, and the row in `rolwijziging` goes. Only now the change counts.

What stops halfway leaves its row in `rolwijziging`. The next change of a role, a restart or a repair first checks the same two things, sends the same fact again with the same key and then takes step 3. Until then no other role changes.

When RegelHet refuses a fact, who asked for it hears that the role was not given or not ended. A change that waited has nobody to tell. When that one is refused, when who decided it has lost the role or when nobody would be left who can give one, it stays in `rolwijziging` as stopped. It no longer holds up other changes, and it goes when a `beheerder` lets it go or when the same role is given or ended after all.

A change waits at most ten seconds for the ones before it, and then the server answers 503. At most five requests of one server take or wait for a turn, and the next one gets 503 at once. Each of the five holds one connection to the database beside the fifteen that a server keeps for all requests.

A role that Grip gave itself is recorded in the name of Grip: that of the invented people of an example, and that of a first administrator who was put in the table. The server does so when it starts, and before every change of a role. When RegelHet refuses one, only that row stays a difference.

### Where the two disagree

A `beheerder` sees each grant on which the facts and the table disagree:

| Difference | What it means | What repairs it |
| --- | --- | --- |
| `staat_klaar` | Decided, and not finished | Grip, by finishing it |
| `gestopt` | Decided, and Grip does not finish it | A `beheerder` who lets it go. Nothing is recorded |
| `niet_vastgelegd` | Counts by the table, without a fact | Grip when it gave the role itself, otherwise a `beheerder` who names it. The fact says who gave the role and who recorded it |
| `telt_niet` | Given by the facts, and it does not count by the table | A `beheerder` who names it, which records the end. The fact says who ended it when the table knows, and otherwise this `beheerder` |
| `wijkt_af` | Counts by the table, and the facts say that it ended or was another role | A `beheerder` who ends it or gives it again. Grip does not choose |

A repair changes what is recorded and never who has which role. A grant that ended without a fact is not recorded afterwards.

The facts change nothing in the budget. No reduction reads them, so RegelHet keeps no row of them and its limit of a thousand rows does not apply.

### What was there before

- A fact from before this decision has no level. `team_totalen` is read as `team` with totals only, and any other role as reading everything. It also ends the role of the same person before it, as it did then. That fact is not recorded again. Where an earlier GDR says `team_totalen`, it means whoever reads totals only.
- The migration does the same to the table. A role that ended because another one took its place is ended by who gave that other one. A change that waits is stopped, because it would have replaced a role that now stays.
- Undoing the migration stops a change that waits, because the old server would end another role for it. A waiting end of a role goes, because the old tables cannot hold it.
- Undoing it fails as long as someone has several roles, and for good once someone had a role with a level that the old tables have no name for, also when that role ended. They would say that this person saw everything. After that only a backup from before goes back.

### Context comes later

Every grant holds for the whole instance, and there is no field for a context yet. It can be added without rework: a grant and its fact get an optional field, and a grant without it keeps meaning the whole instance. The two functions that decide on access then also need to know what a question is about.

## Consequences

- Without RegelHet nobody gets or loses a role, also not when that is urgent. Someone with access to the database can still end a session or a role by hand. The latter shows as `telt_niet`. Look at `rolwijziging` too: a change that waits there still counts later. It stops by itself only when who decided it lost the role or when nobody would be left who can give one, so otherwise delete the row.
- Between step 2 and 3 the fact is there and the change does not count yet. When a server stops exactly there, that lasts until one of the three moments above. A role that ends counts until then.
- To give someone another level, a `beheerder` ends the role and gives it again. In between the person does not have it.
- Nothing compares the two by itself and nobody gets a message. A difference shows to whoever asks for it.
- The comparison covers who has which role now. It does not see that a row of an earlier role has no fact, or that such a row, a day or who gave a role was changed by hand.
- Every request that changes or compares roles reads all facts of the instance, also those about the budget. That takes longer as they grow in number, and it happens in turns. An unknown person, organisation or grant never needs RegelHet.
- One request can finish a waiting change and then fail on its own. So after a failure the server looks at the table once more, and the answer only speaks of the role that was asked about.
- Asking for what is so already gives 200, also without RegelHet. When Grip knows that a change of that same role waits or was stopped, or that the facts do not say that the person has it, the answer is 503. One gap is left: when RegelHet does not answer, nobody can see a difference that is only in the facts, so then the 200 says that the role counts and not that the two agree.
- Someone who changes more than five roles at the same moment has to send some of them again. In return, role requests never take more than ten of the forty places of a server: five for a turn, and five that got none and only read the facts.
- A server uses at most twenty connections. PostgreSQL allows a hundred by default, so count them, with those of RegelHet when it uses the same PostgreSQL, before running more servers of one instance.
- Whoever can write in the database can still give a role. When such a row says that Grip gave it, Grip records it as its own.
- An example starts without RegelHet too. Its roles are then recorded at the first change of a role, a restart or a repair. In a preview RegelHet can start later than the server, so this happens there.
- Role facts make RegelHet use a little more memory. With 60 claims in one year, 2000 of them raised the peak of an overview from 77 to 89 MB, and its time from 0.13 to 0.33 seconds.
- The regulation of the budget refers to that of the roles in an article that nobody asks. RegelHet loads only regulations that another one reads from.
