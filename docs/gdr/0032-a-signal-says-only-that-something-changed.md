# GDR 0032: A signal tells open screens that something changed, and never what

- Status: accepted
- Date: 2026-12-29

## Context

Several people look at the same budget. When someone records something, the others see old amounts until they load the page again.

What a person may see depends on their role (GDR 0006 and 0023). A message with the change in it would need that decision in a second place. And every screen that reads makes RegelHet compute a whole year, one at a time, with room for eight. Many screens that read at the same moment would refuse each other.

## Decision

An open screen follows `GET /api/v1/gebeurtenissen`, a stream of server-sent events. When something was recorded, or perhaps recorded, it gets a signal and reads again through the API that it already uses.

- **A signal says nothing about the change.** It holds one random value that differs from the one before. There is one kind of signal, also for a role. A new kind, or a signal with content, needs a new decision.
- **Whoever may read the budget may follow**, so every role. The server checks the session and the role again before every signal and every 30 seconds, and closes the stream when they no longer hold or cannot be checked.
- **The server repeats the last value every 30 seconds.** A screen that hears nothing for 70 seconds opens a new stream, because a proxy can keep a dead one open without an error.
- **A screen starts with the stream.** It reads after the first value, so whatever is recorded later gives a signal. When that value takes longer than a second it reads anyway, and once more when the value comes.
- **Screens get a signal one after another, three seconds apart.** The overview asks RegelHet for a year three times. A screen whose stream broke off names the last value it had and takes its turn too, because after a restart they all come back at once. It joins at the back, and a stream that closes gives its turn back, so nobody holds up the others by coming back again and again.
- **A screen never changes under someone who is filling something in.** While a panel is open nothing is read. The screen catches up when it closes.
- **A reading in the background never breaks a screen.** When it fails, the screen keeps what it shows and tries again after 15 seconds, and then less and less often.
- **A refused stream makes the screen read.** The browser does not tell a screen why. When the session or the role has ended the API says so, and the screen stops showing what it had.
- **An open stream holds no database connection and no thread.** One server keeps at most 100 open, of which 10 for one person, and refuses the next with 503.

Whatever changes something that a screen shows calls `changed()` on the client of RegelHet, after it can be read. Recording a fact does that, and so does every step of a change of a role that the people screen shows: that it counts, waits, stopped or is gone.

## Consequences

- Everyone with a role learns that something was recorded and roughly when. A `team_totalen` who gets a signal and sees no difference knows that something changed that they may not see. They do not learn what, by whom, for which year, or whether it was a role.
- A missed signal does no harm. The screen compares the value with the last one it knows, also after the stream broke off or the tab was hidden. After a restart the value is new, so every open screen reads once more.
- With many open screens the last one is late: up to a minute and a half with 30, and five minutes with 100.
- When a session or a role ends, a screen that nobody touches can show the amounts for almost a minute more, or until its panel closes. The API itself refuses at once.
- A connection that died without an error can leave a screen behind for 70 seconds.
- Whoever gets no place still sees everything, and reads again at every attempt to get one. Those come at most five to ten minutes apart.
- The signal stays within one server. When an instance runs on more than one, a screen on another server hears nothing until this uses something that they share, such as the notifications of PostgreSQL.
- What reaches the data outside the server, such as an import or a change by hand, gives no signal.
- A stream never ends by itself, so a server that stops waits one second and then breaks off what is left, and logs an error for it. That can be a write too. Its form then says that the outcome is unknown. A claim is sent again with the same key, which records nothing twice (GDR 0027). A role has no key: the same choice can be sent again (GDR 0028).
- Over HTTP/1.1 a browser opens at most six connections to one server. Only a tab that is looked at has a stream, but six windows side by side take all six, and then nothing in Grip loads in that browser until one of them closes. HTTP/2 does not have this limit, so serve a real instance over that.
