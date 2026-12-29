# GDR 0030: An export holds the whole instance and goes only into an empty one

- Status: accepted
- Date: 2026-12-28

## Context

An export of all facts has to give the same state in an empty instance (GDR 0004), and the chronicle is only as safe as the backup of the database (GDR 0017). RegelHet has no export or import. It gives nobody the facts of the granter, and recording the facts again would give them other identifiers, numbers and moments.

## Decision

`just export` reads the tables of RegelHet and of Grip directly and writes two files in JSON Lines:

- `feiten.jsonl` holds what RegelHet keeps: every column of the facts of both cells, the last number of each cell, the keys of the requests with their answers, and the clock.
- `rijen.jsonl` holds the tables of Grip, with the names and the typed texts that a fact only refers to (GDR 0005), and the identifiers of the instance and its granter (GDR 0034).

Both come from one moment of the database. The first line of each names the form of the file, the export, the versions of Grip, RegelRecht and the tables, and a checksum of the rest. The export prints one control number over both files, to be kept somewhere else.

`just import` loads both files, or nothing, in one transaction. It refuses:

- an instance that holds any fact, key or row of Grip, except the identifiers that its server remembered
- an instance with other identifiers than the export, in its settings or in its database, because every fact holds them
- a file that is damaged or cut off, two files of different exports, and a control number that differs or is missing
- an export of another version of RegelRecht or of the tables
- facts whose numbers do not follow each other up to the last number of their cell, or that miss what RegelHet needs to read them

Whoever lost the control number has to say so with `--zonder-controlegetal`, and gets a warning.

An instance that does not remember its identifiers yet is not exported, because nobody could load that export.

With another commit of Grip and the same tables and RegelRecht it loads the export and warns. It also warns when the commit is the same but had changes that were not committed.

An export reads with an account of its own, which can read these tables and change nothing. The export refuses an account that can change or make anything in these schemas, make a schema in the database or make accounts, and one that belongs to another role. The account has a known password only on the development database, like the account of Grip there. For every other database someone has to choose one, and the account is only made in the database that it is for. An import uses the account that owns the tables.

This is the one exception to the rule that the code of Grip never writes in the schema `regelhet` (GDR 0017).

## Consequences

- Whoever holds the files has everything, without a role or a data class (GDR 0006). So the commands exist only for who runs the database, and never as a route of the API. The files are readable for their owner only, and a place inside a git repository is refused.
- The commands print nothing of what is in the files, and a row that the database refuses does not end up in its log.
- The keys come along, so a request that is sent again after an import is still recorded once. A change of a role that waits (GDR 0028) depends on that.
- Sessions stay behind, of Grip and of RegelHet. Everyone signs in again.
- A name or a text that was removed is still in an export from before that. Whoever loads such an export has to remove it again, and an export has to be destroyed when what is in it has to be.
- An older export is loaded with the version of Grip that made it, and updated after that. So a commit that made an export has to stay in the repository.
- The checksum shows damage. Whoever can change a file can also change the checksum, so only the control number shows that. Without it, a changed export can give someone another role.
- The files are not encrypted. That is up to the place where they are kept, and has to be decided before there is real data.
- Making an export is not recorded as a fact, because it changes nothing in the administration. Neither is an import: the facts say what they said before.
- The export refuses a table of RegelHet that it does not know, so a new version of RegelRecht cannot leave something out without a word.
- Grip and RegelHet still share one account (GDR 0021). When they get their own, whoever makes the export account or imports needs an account that can reach both.
