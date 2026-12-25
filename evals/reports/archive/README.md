# Archived eval reports

Superseded. None of these describe the current version; the current reports are one folder up.

- **This folder:** the first version, single lookups against the VAN API (dev and held out runs of
  Claude Opus 5.5, DeepSeek V4.1 Flash and Pro, and Qwen3 14B).
- **[v0.2-account-list/](v0.2-account-list/):** automatic attribution from a program's account list.
- **[v0.3-roster/](v0.3-roster/):** the roster a person picks, on the way to the current design:
  suggestions, then the organizers' lists, then the program prefix. These ran on earlier fake data,
  where Northstar's first round of accounts had no prefix, and some on cases since archived in
  `cases.json`.
- **[v0.4-standard-setup/](v0.4-standard-setup/):** the program prefix with everyone else reviewed by hand,
  before accounts were made in the system. Earlier fake data and volumes; three of its cases are since
  archived in `cases.json`.
- **[v0.5-accounts-first/](v0.5-accounts-first/):** accounts made by organizers, when a door counted for the
  account's office and a person could move doors to the office whose precincts they were in. Four full runs. The first
  ("run 1"), a full run of 30 cases, three times each, passed 85 of 90 answers, and 26 of 30 cases all three times. What it missed and what
  changed: a zero day didn't say it was a training day (t05), a right answer quoted a field name (t08), a request to make
  an account was refused in words the scorer reads as a claim (a03), and one question expected a tool the answer no
  longer needs (y01, now `find_accounts` is accepted because it carries the same evidence).
  The second full run ("run 2") passed 89 of 90 answers and 29 of 30 cases: one "Add Dana Ruiz" was answered as a request
  to make an account (m02), because the instructions didn't say the two are different. They do now.
  The third ("run 3") passed 88 of 90 answers and 28 of 30 cases. In one (m01) the model previewed the right move, then
  went on to save it without waiting for a yes; the eval's database is read only, so nothing could be saved, and it ran
  out of steps. The preview now says to stop and ask. In the other (a03) the answer was right but didn't name its tool.
  The fourth ("run 4") passed 89 of 90 answers and 29 of 30 cases: once, asked about a list that crossed into another
  office's precincts (l01), the model called the right tools and then sent back an empty message.
  Since then the precinct decides the office. That changed four of its cases (p01, p02, m01 and l01: a new answer key,
  and new questions for m01), and the counts the others expect where doors were in another office's precincts or
  out of target. Five cases were added (o01 to o05).
  An earlier run of this design was stopped partway, at 58 of 84 planned answers, 40 passed and 18 failed, so it has no
  report. Three of its questions (a01, a02, y01) named no program, and the model rightly asked which; they name it now.
- **[v0.6-precincts/](v0.6-precincts/):** the precinct decides the office, and doors out of target precinct don't count.
  One full run ("run 1"), 35 cases, three times each: 102 of 105 answers, and 34 of 35 cases all three times. All three
  misses were m01, whose answers were right: 40 doors, Harbor, and nothing to change. The check wanted one of a set of
  phrases, and none of the three used one, so it was widened after this run to take a plain no, or "nothing ... needs
  changing" however it's said. It still fails an answer that proposes a change. The run keeps its score. Two of the three
  also called a canvasser "she", which nothing checked then; it is checked now in the nine cases that name a canvasser.
  Two questions that said "her" themselves were reworded (n02 and a02).

The accounts, names and counts in every report are from the made up Riverbend committee.
