# GDR 0035: An explanation is written together, and fixed when the request is sent

- Status: accepted
- Date: 2026-12-31

## Context

Several people write the explanation of a request, at the same moment and also without a connection. GDR 0010 chose Yjs for that. Yjs merges what everyone typed without asking anyone, so it needs a place that keeps the merged document and passes on what changes.

What people type is not a fact. Once it is sent a fact names it, and from then on it may not change (GDR 0005).

## Decision

A request starts as a draft, in the table `concept`: what it is about, who made it and when, the document of Yjs, and when it was fixed. Its identifier is also that of the claim that the request becomes, so a draft never gets the identifier of a claim that exists.

- **`document` is the only column with bytes.** A document of Yjs is typed text in another form, with where everyone typed. This adds to GDR 0021, and the test of the tables allows no other column.
- **A draft is not recorded.** Beginning, changing or throwing one away changes nothing in the administration.
- **Everyone who may ask for an expense writes in every draft.** That is a new permission, for a `beheerder` and `team`.

### The connection

An open draft has a WebSocket at `/api/v1/concepten/{id}/document`. It speaks the format of y-websocket. The text is `toelichting` in the document.

- **What someone types is stored before anyone else sees it.** The server merges it into the row while it holds a lock on that row. So a crash loses nothing that others saw, and two servers never lose a letter.
- **Access is checked at every change that is stored, and every 30 seconds.** Someone whose session or role ends stops at the next letter.
- **Only pages of Grip itself connect.** A browser opens a WebSocket for any site and sends the cookie along. So the server compares `Origin` with `Host`, and refuses who sends none. Where the cookie needs https, `Origin` does too.
- **A page says for whom it was opened**, as `persoon` in the address. When someone else signed in meanwhile, in another tab, the server closes with 4401. So nobody types in the name of someone else.
- **A route with a WebSocket declares its permission too**, with `RequiresOnSocket`. The server does not start without it.
- **Who is looking is passed on and never stored.** The name comes from the session. What the sender says about it is thrown away. Someone who is busy hears only the last of each tab.
- **Every update is checked before Yjs reads it.** Only typing in the one text and removing from it gets through. The library took 8 GB of memory for five wrong bytes, and hung on others.
- **Yjs reads in a process of its own.** Everything that the library does with what people send happens in one of two workers: merging, opening and taking the text. Nothing else in a process runs while the library works, and a message of 40 kB can keep it busy for 17 seconds, a larger one for minutes. We tried to work out beforehand what a message would take, and there was always a message that got past it. A worker ends at 1.5 seconds of work, at 2 seconds in all and at 160 MB of memory. The system itself does that, so it also works when the library hangs. The message is refused then, its connection closes, and a new worker starts.
- **Whatever is stored can be opened.** A document that takes the library more than a quarter of a second to open is refused before it is stored, and so is a message that takes that long to add. A browser needs up to five times as long for the worst of them, which is 1.3 seconds. A document of 25,000 parts from real typing takes 0.05.
- **The server writes an update again in as few parts as it takes**, and stores and passes on that one. The library joins what someone typed in a row letter by letter, and keeps every copy until the last. That took 600 MB for a message of 200 kB. Yjs joins these parts itself, so the text stays the same.
- **An open connection holds no connection to the database and no thread.**

The limits are 50,000 characters of text, 1 MB and 25,000 parts for a message and for a document, 40 messages a second after the first 200, and 100 connections on one server, of which 10 for one person. Who sends more often waits. Who does not read what comes in is disconnected, after 200 messages or 4 MB. In a test with real Yjs, 40,000 changes by three people gave a document of 22,000 parts.

This is what the limits do and do not guarantee:

- No message stops the rest of Grip, and another draft goes on while a worker is free. But whoever waits for a worker holds one of the 40 threads that the rest of Grip needs too. With 10 connections that kept sending the worst message and 45 tabs that waited, another call waited up to 4.8 seconds.
- The lock on a draft lasts about as long as one message takes, some 2.5 seconds. It can last twice that when a worker dies and a new one gets the same message.
- Someone who keeps attacking two drafts at once keeps both workers busy. Then others wait for their turn, at most 10 seconds, and after that their screen says that there is no connection and tries again. Nothing that they typed is lost. The role of that person ends it.
- Someone can still make a draft that freezes a browser for about a second when it opens, and for longer by sending more of the same. That only touches who has that draft open, and throwing the draft away ends it.
- macOS does not keep to a limit on memory. So on the computer of a developer only the time counts, and one message can take more than 1 GB for a moment. A worker that took more than the limit ends after its answer.
- On a machine that is very busy an ordinary message can reach the 2 seconds. That counts as no connection, not as too long, so it comes again later.

The server closes with 4000 and the status that the API would give, because a browser tells a page nothing else:

| Code | What it means |
| --- | --- |
| 4400 | This is not what a screen of Grip sends |
| 4401, 4403 | Signed out, or not allowed any more |
| 4404 | The draft was thrown away |
| 4409 | The text is fixed |
| 4413 | Too long, in too many parts, or too much work |
| 4503 | Too many connections, too slow, too busy, or it could not be stored. Try again later |

### In the browser

A screen keeps a copy of the document in the browser, so people type on without a connection and what they typed comes along later, also after the page was closed.

- The copy is of one person. Someone else who signs in on that browser does not get it, and signing in removes what others left there.
- It goes when the text is closed and everything in it is stored, when the draft or the permission is gone, and when that person signs out.
- It stays as long as it can hold something that was not stored. Also when a session ends by itself, and when the text was fixed, because RegelHet can still refuse the request.
- When a text is fixed or thrown away while something was not stored, the screen says so and keeps the words there, so they can be copied.
- A text that was never fetched stays locked. Otherwise someone would write in an empty field while colleagues have a text.

What someone changes is passed on as small changes, whole words and marks apart. So bold for one word and a change of that word by someone else go together. When someone types over a word that a colleague makes bold at that moment, a mark can end up inside the new word. No letter is lost or doubled.

### Fixing the text

Sending a request fixes its text first. In one transaction the server locks the draft, takes the text, keeps it in `tekst` as `toelichting`, and marks the draft. Then it closes every connection with 4409. A text with nothing to read in it is refused.

What nobody sees does not come along, because someone can paste it without knowing: control characters, and signs that mark a direction. A tab becomes four spaces. Only a sign that turns the text around stops the request, because readers would see something else than the sender did. The answer says where it is.

- A fixed text never changes. The document stays as it was, and nothing is merged into it any more.
- Sending the same request again finds the same text, so it is recorded once (GDR 0027).
- One person sends a draft at a time, over all servers.
- A draft that was fixed stays in the list until its request is recorded, marked as `vastgezet`. So nothing is lost when a server stops halfway: sending the request again finishes it. It cannot be thrown away.
- Whoever opens such a draft gets its text and then 4409. Once the request is recorded only 4409 follows, because who may read the text is then up to the request.
- When RegelHet refuses the claim, people can type in the draft again. The server first checks that no claim has this identifier. When it cannot tell, the draft stays fixed. No fact names the text that was taken then, so that is removed, and the next time there is a new one.
- When the claim was recorded and the request can never follow, the text goes on in a new draft with a new identifier (GDR 0037).

## Consequences

- The server asks RegelHet for all facts to see whether a fixed draft became a request. It asks once for each draft and again after a restart. For a draft that stays fixed it asks again after something was recorded, and otherwise once a minute. When RegelHet gives no answer, the list still comes, and the draft is in it as `vastgezet`.
- On more than one server, people on another server see new text when someone types there, and otherwise within 30 seconds. They do not see who looks elsewhere.
- Removing an explanation for good means emptying the text and removing the draft, because its document holds the same words. It also holds what was typed and removed again only as a length, not as words.
- What someone typed without a connection does not come along when a colleague sends the request before that person is back. The screen says so.
- Who closes the browser without signing out leaves the text of the drafts in it.
- A draft that is never sent stays until someone throws it away.
- Someone who sees only totals (`alleen_totalen`) reads the description and the explanation of every draft, also about a function. So an amount or a name that they may not see does not belong in either.
- A draft comes along in an export (GDR 0030), and so does one that waits to be sent.
- After 10 million typed characters in one browser tab the server refuses that tab. A page that is loaded again counts from zero.
- The check of an update follows the first format of Yjs. A second format, or formatting in the document itself, needs a change there.
