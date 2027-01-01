# ngpvan-mcp, explained simply

A plain words guide to what this project is, how it works and why it's built the way it is.

## The one sentence version

Organizers make each canvasser's account, each door counts for the office whose precinct it's in, and an AI assistant can answer "how did Eastside do yesterday?" from that, without ever seeing a voter's name or
number.

## The problem

A campaign or coalition often has more than one field program working inside the same VAN committee. VAN
records every knock, but the count an organizer needs is "our knocks".

The usual way to sort that out is labels: the list's name, the script, the walk type. People set those by
hand, every day, and they slip. One wrong pick and a day of real doors goes missing from the report.

## Start with the account

An account is set once, by someone who knows the canvasser. So that is where this starts:

1. An organizer makes the account on their office's account page, a separate tool. This one doesn't make accounts.
   It reads the record: whose account it is, which office, who made it and when.
2. From that day, its doors in your target precincts count, for the office that has the precinct.

That's it. Nobody picks a roster. The wrong script, the wrong walk type or a list named for another office
changes nothing. (In this demo the links go to a demo of an account
maker. It has its own made up data, so an account made there won't show up here.)

If a program's accounts already exist, it can import them by their shared prefix, like NSF_, and add anyone
else by hand.

If someone's account was made somewhere else, there's a search. Type any part of the name, tick the person, pick
the office, look at the preview, and Confirm. Or tell the chat, "Add Dana Ruiz to Eastside".

## Which office gets the door

Each office has its own precincts. They're in the precinct tracker, a spreadsheet with a tab for each office, the kind
programs already keep. The system reads a downloaded copy of it. A door goes to whichever office has its precinct. It doesn't matter who knocked it.

Lena is on Eastside's team, but 40 of Lena's 83 doors on Oct 15 were in Harbor's precincts. Those 40 are in Harbor's
count, automatically. Lena still gets credit for all 83. Nobody has to answer anything.

If VAN doesn't say what precinct a voter is in, the door stays with the office of the account, and the system says how
many of those there are. It doesn't guess.

## The one warning

What if a door is in a precinct that's on nobody's list? It's **out of target precinct**. It doesn't count for anyone,
and the system says so, once for each list each day:

> All 120 doors on list 35536745-88712 (Harbor turf 12) are in precinct 510, out of target. Oct 15, walked by Theo Brandt
> 62 and Wren Oduya 58. They don't count.
>
> Update the tracker to include this precinct, or speak with the organizers to make sure only target precincts are
> knocked.

It doesn't say why it happened, because the data doesn't say. The word "tracker" in the warning opens the
spreadsheet. If the precinct is one of yours, add it there and give the system a fresh copy, and its doors count, the
old ones too.

## The one question

Most of what's left in a shared committee is other people's work, so the system stays quiet about it.

**"Is Dana yours?"** Dana's account isn't on the record, but Dana walked the same lists as Eastside's people,
at the same hours, on 4 days. The system shows that and asks. Dana's doors don't count until someone says
yes. It says "probably Eastside" and why, never that Dana is in Eastside.

## What people said

A door is more than a knock. The canvasser asks questions and saves the answers: who the voter supports, what matters
most to them, whether they want a yard sign. The system loads those too, and counts them the same way: the account
says whose they are, and the precinct says which office.

> Mayor support: support 64% (690 of 1,081 people who answered), undecided 20% (220), oppose 8% (83).

Every percentage says how many people it's out of, because each question goes to different people. Only supporters
are asked about a yard sign, so "33% said yes" means 33% of the supporters who answered, not of everyone.

**Activist codes** are check boxes, like "Ride to vote" or "Renter". One person can have three, so 1,620 codes is 686
people. The system always says which one it's counting.

It can also show whose answers look different. Priya has 97% support in an office where everyone else has 55%. The system says
"something to look at", never why. And it can show who has conversations with no answers saved.

If an answer doesn't show who saved it, and doesn't go with a knock that would say, it's in nobody's count, and the system says
how many of those there are. The made up canvassers' script is in [demo-script.md](demo-script.md).

## The log

Every one of those answers goes in the Decisions page: who decided, when, why, and the numbers before and
after. Nothing in it is ever changed or removed. Undoing something adds a new entry. The knocks from VAN are
never edited either, so anyone can go back and see how a number came to be.

## The pieces

```mermaid
flowchart LR
    VAN[(VAN)] -->|"export job, on a schedule"| P[Puller]
    P --> DB[(Local database)]
    F[Account record, goals, training days,<br/>each office's precincts] --> DB
    DB <--> R[Review page]
    R <--> O1[Organizer answering<br/>questions]
    DB --> S[ngpvan-mcp server]
    S <-->|tools| A[AI assistant]
    A <--> O[Organizer]
```

- **The puller** asks VAN for every knock, survey answer and activist code that changed since last time (VAN's Changed Entity
  Export), waits for the files, and loads them into a small local database. It also looks up each
  person's precinct, once, and keeps nothing else about them. It runs on a timer, so nobody waits on VAN
  while asking a question.
- **The review page** is a simple local web page with three parts: Chat, Roster (accounts, import
  and decisions) and Results, which opens with
  whatever needs an answer. Roster and Results have a tab for each office, so an organizer can look at just theirs. Every change is previewed first ("Preview: nothing is saved yet").
- **The server** answers from the database through a handful of tools: results by office, person
  or day; goal progress; who's behind pace; the roster; who to ask about; looking up an account by name; and what people said at the doors.
- **The assistant** picks the tool, reads the answer, and tells the organizer, including what the
  number covers and anything a person should answer.

## Why not just give the assistant VAN access?

The assistant doesn't need voters' names or phone numbers to count doors, and every value it sees
could end up in a chat log. So the server keeps the data and hands over counts. It's read only by
default. The one thing it can change, when someone turns it on, is who is on the program's roster, in the local database and never in VAN, and even then it needs a preview first and a matching token
to apply it. On the review page a person taps Confirm. In another assistant, the token only proves the change matches its
preview, so the person's check is that assistant's own "allow this?" prompt. Every call is written to an audit log.

## How it was tested

There's no live VAN key yet, so everything runs on a made up committee, "Riverbend", built to the
shape of the real export and to the problems shared committees run into in practice. Every
fake account carries a label saying whose it really is. The tests check that nothing counts unless the
account is on the record or a person said yes, that a wrong script, walk type or list name changes no total,
that the only people asked about are Northstar's own (never the other vendor's), that each door counts for one office
at most, and that adding a precinct to the tracker brings its past doors in. The data was made up to fit this setup, so this shows the
rules working as designed, not how well they would do in a real committee. The eval asks a model 72 organizer
questions, three times each, and scores every answer against totals added up from those labels. 38 of the questions are
about survey answers and codes. DeepSeek V4.1 Flash, a small and cheap model, got 214 of the 216 answers right.
