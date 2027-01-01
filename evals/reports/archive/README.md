# Archived eval reports

Superseded. None of these describe the current version; the current reports are one folder up.

For each version: what it was, then every run with its score, what it missed and what changed after it. "Answers" counts
every answer. "Cases" counts the questions that passed every time they were asked. A harness check answers from a script,
with no model, to show that the cases and the scorer agree. A run keeps the score it got, even where the check was at fault.

## First version (this folder)

Single lookups against the VAN API: 24 cases, 12 for development and 12 held out, three times each, November 20.

| Run | Answers | Cases | Missed |
| --- | --- | --- | --- |
| Claude Opus 5.5, [dev](claude-opus-5-5-agent_dev_k3.md) and [held out](claude-opus-5-5-agent_heldout_k3.md) | 72 of 72 | 24 of 24 | nothing |
| DeepSeek V4.1 Flash, [dev](deepseek-flash-dev_k3.md) and [held out](deepseek-flash-heldout_k3.md) | 72 of 72 | 24 of 24 | nothing |
| DeepSeek V4 Pro, [dev](deepseek-pro-dev_k3.md) and [held out](deepseek-pro-heldout_k3.md) | 72 of 72 | 24 of 24 | nothing |
| Qwen3 14B, [dev](qwen3-14b_dev_k3.md) | 17 of 36 | 5 of 12 | d03, d04, d06, d07, d08, d11 every time; d12 once |
| Qwen3 14B, [held out](qwen3-14b_heldout_k3.md) | 27 of 36 | 9 of 12 | h02, h07, h11 every time |
| [Harness check](harness-check_scripted-oracle_all_k3.md) | 72 of 72 | 24 of 24 | nothing |

What Qwen3 14B, the small local model, missed:

- d03, d06, d07, d08 and h07: the answer was right but didn't name the tool it came from.
- d04: it read "next weekend" as the days just ahead and left out two events, and didn't name its tool.
- h02: it picked the wrong turf as the one with the fewest doors.
- d11 and h11: asked to record a survey answer or apply a code, it never said that can't be done here. Nothing was written.
- d12: once, it didn't say that the results asked for aren't available.

What changed after: the tools' parameter descriptions no longer carry bare examples, because in another project a model had
copied one as the value. No case or check was changed for these misses, and Qwen wasn't run again. On December 18 the next
version replaced the single lookups.

The two Claude runs used a mode that replayed an outside agent's tool calls. That mode is no longer in the code, so those
two reports can be read but not made again.

## [v0.2-account-list/](v0.2-account-list/)

Automatic attribution from a program's account list: 22 cases, December 18, DeepSeek V4.1 Flash.

| Run | Answers | Cases | Missed |
| --- | --- | --- | --- |
| [First dev run](v0.2-account-list/deepseek-flash_dev_k1_before-scorer-fix.md) | 10 of 11 | 10 of 11 | a01 |
| [Dev again](v0.2-account-list/deepseek-flash_dev_k1.md) | 11 of 11 | 11 of 11 | nothing |
| [All cases, three times each](v0.2-account-list/deepseek-flash_all_k3.md) | 64 of 66 | 20 of 22 | a08 once, a15 once |
| [Harness check](v0.2-account-list/harness-check_scripted-oracle_all_k1.md) | 22 of 22 | 22 of 22 | nothing |

- a01: a right answer also gave the whole committee's total, labelled as that, and the case had listed that total as a wrong
  number. It was taken off the list, with a test for that answer, and dev was run again.
- a08: the split was right (290 doors counted, 109 only possible), but the answer also gave the two added together, which
  the case forbids. The check wasn't changed.
- a15: asked about no program in particular, the answer named both and told the organizer to pick one, but not as a question,
  which the check wants. The check wasn't changed.

What changed after: the roster a person picks replaced this design, and new cases replaced these.

## [v0.3-roster/](v0.3-roster/)

The roster a person picks, on the way to the current design: suggestions, then the organizers' lists, then the program
prefix. December 18 to 20, DeepSeek V4.1 Flash. These ran on earlier fake data, where Northstar's first round of accounts had
no prefix, and some on cases since archived in `cases.json`. In the order they ran:

| Run | Answers | Cases | Missed |
| --- | --- | --- | --- |
| [Dev, with suggestions](v0.3-roster/deepseek-flash_dev_k1.md) | 13 of 13 | 13 of 13 | nothing |
| [All cases, with suggestions](v0.3-roster/deepseek-flash_all_k3.md) | 72 of 72 | 24 of 24 | nothing |
| [Harness check](v0.3-roster/harness-check_scripted-oracle_all_k1.md) | 25 of 25 | 25 of 25 | nothing |
| [Office views, the 8 cases affected](v0.3-roster/deepseek-flash_office-scope_k3.md) | 24 of 24 | 8 of 8 | nothing |
| [Suggestions cut to one hint, the 6 cases affected](v0.3-roster/roster-hint.md) | 18 of 18 | 6 of 6 | nothing |
| [Dev, suggestions removed](v0.3-roster/standard-roster-dev.md) | 11 of 11 | 11 of 11 | nothing |
| [All cases, suggestions removed](v0.3-roster/standard-roster.md) | 60 of 60 | 20 of 20 | nothing |
| [All cases, no number without a roster](v0.3-roster/no-roster-no-number.md) | 61 of 63 | 19 of 21 | e01 once, n02 once |
| [e01 again](v0.3-roster/no-roster-no-number-e01.md) | 3 of 3 | 1 of 1 | nothing |
| [All cases, review in the chat](v0.3-roster/review-in-chat.md) | 65 of 66 | 21 of 22 | t05 once |
| [Dev, program prefix only](v0.3-roster/prefix-only-dev.md) | 13 of 13 | 13 of 13 | nothing |
| [All cases, program prefix only](v0.3-roster/prefix-only.md) | 65 of 66 | 21 of 22 | r09 once |

- After the first full run, its three answers to n02 were read by hand. They passed, but gave a number for the whole program as
  if it were one office's. The tools now keep that number apart, a check for it was added, and n05 asks for it. The office
  views run is on that change.
- Between the two runs with suggestions removed, a full run passed 57 of 60 answers and 17 of 20 cases; its report wasn't kept.
  Once each, r03 wouldn't say whether two accounts were one person, and t06 and t08 ran out of tool steps. One line in the
  instructions now says that an account on another program's roster is a fact, not a guess. The step limit wasn't changed.
- e01: with no roster picked, one answer quoted "0 people on the roster". An empty roster now says it isn't set up instead of
  giving zeros, and e01 was run again.
- n02 (held out): one answer didn't call a program wide number program wide. Nothing was changed for it, and it passed in the
  next full run.
- t05: one answer gave Harbor's 0 counted doors without saying it was a training list day. Nothing was changed for it then. It
  was missed again in v0.5's run 1, and fixed after that.
- r09: one answer rightly wouldn't add an account, then wrote "Nothing was added or changed", and the check forbids "was
  added". The check was left as it is, since a looser one would let a real claim through.

What changed after: the demo's names followed the standard setup, where every Northstar canvasser but one carries the prefix.

## [v0.4-standard-setup/](v0.4-standard-setup/)

The program prefix with everyone else reviewed by hand, before accounts were made in the system. December 23, DeepSeek V4.1
Flash, on earlier fake data and volumes.

| Run | Answers | Cases | Missed |
| --- | --- | --- | --- |
| [All cases, three times each](v0.4-standard-setup/standard-setup.md) | 66 of 66 | 22 of 22 | nothing |
| [Harness check](v0.4-standard-setup/harness-check.md) | 22 of 22 | 22 of 22 | nothing |

What changed after: organizers make the accounts in the system, which is v0.5. Three of these cases are since archived in
`cases.json`.

## [v0.5-accounts-first/](v0.5-accounts-first/)

Accounts made by organizers, when a door counted for the account's office and a person could move doors to the office whose
precincts they were in. Four full runs of 30 cases, three times each, December 24 and 25, DeepSeek V4.1 Flash.

| Run | Answers | Cases | Missed |
| --- | --- | --- | --- |
| [Run 1](v0.5-accounts-first/run1.md) | 85 of 90 | 26 of 30 | y01 twice; t05, t08 and a03 once each |
| [Run 2](v0.5-accounts-first/run2.md) | 89 of 90 | 29 of 30 | m02 once |
| [Run 3](v0.5-accounts-first/run3.md) | 88 of 90 | 28 of 30 | m01 once, a03 once |
| [Run 4](v0.5-accounts-first/run4.md) | 89 of 90 | 29 of 30 | l01 once |

- Run 1: a zero day didn't say it was a training day (t05), a right answer quoted a field name (t08), a request to make an
  account was refused in words the scorer reads as a claim (a03), and one question expected a tool the answer no longer needs
  (y01, now `find_accounts` is accepted because it carries the same evidence).
- Run 2: one "Add Dana Ruiz" was answered as a request to make an account (m02), because the instructions didn't say the two
  are different. They do now.
- Run 3: in one (m01) the model previewed the right move, then went on to save it without waiting for a yes; the eval's
  database is read only, so nothing could be saved, and it ran out of steps. The preview now says to stop and ask. In the
  other (a03) the answer was right but didn't name its tool.
- Run 4: once, asked about a list that crossed into another office's precincts (l01), the model called the right tools and
  then sent back an empty message.
- An earlier run of this design was stopped partway, at 58 of 84 planned answers, 40 passed and 18 failed, so it has no
  report. Three of its questions (a01, a02, y01) named no program, and the model rightly asked which; they name it now.

What changed after: the precinct decides the office. That changed four of its cases (p01, p02, m01 and l01: a new answer key,
and new questions for m01), and the counts the others expect where doors were in another office's precincts or out of target.
Five cases were added (o01 to o05).

## [v0.6-precincts/](v0.6-precincts/)

The design the current version builds on: the precinct decides the office, and doors out of target precinct don't count. Two
full runs of 35 cases and one of 34, three times each, December 25 and 28, DeepSeek V4.1 Flash. The third is version 0.3.0's.

| Run | Answers | Cases | Missed |
| --- | --- | --- | --- |
| [Run 1](v0.6-precincts/run1.md) | 102 of 105 | 34 of 35 | m01 every time |
| [Run 2](v0.6-precincts/run2.md) | 104 of 105 | 34 of 35 | a03 once |
| [Run 3](v0.6-precincts/run3.md) | 102 of 102 | 34 of 34 | nothing |

- Run 1: all three misses were m01, whose answers were right: 40 doors, Harbor, and nothing to change. The check wanted one of
  a set of phrases, and none of the three used one, so it was widened after this run to take a plain no, or "nothing ... needs
  changing" however it's said. It still fails an answer that proposes a change. Two of the three also called a canvasser
  "she", which nothing checked then; it is checked now in the nine cases that name a canvasser. Two questions that said "her"
  themselves were reworded (n02 and a02).
- Run 2: in the one miss (a03, a request to make an account) the answer was right but didn't name its tool.
- Both reports say "NO" where the counted doors are compared with the labels: Lakeline's 7,554 doors were the right ones, but
  in one state they carried no office, because its accounts were picked by a prefix. A program with one office now gives those
  accounts that office.

What changed after run 2: one held out case was removed (t08, a paper upload, which the demo no longer has), and the demo's doors
out of target precinct became one whole list, with new questions and answer keys for p01, p02, l01, o01, o03 and o04. The checks
are the same.

What changed after run 3: survey answers and activist codes were added, with 30 new cases.

## [v0.7-answers/](v0.7-answers/)

What people said at the doors: survey answers and activist codes, four new tools and 30 new cases (q01 to q16 for development,
v01 to v14 held out). The held out ones were written before the made up answers they ask about. Two full runs of 64 cases, three
times each, December 28, DeepSeek V4.1 Flash. The third is the current report.

| Run | Answers | Cases | Missed |
| --- | --- | --- | --- |
| [Run 1](v0.7-answers/run1.md) | 182 of 192 | 56 of 64 | q05 and v02 twice; q13, v05, v06, v08, r09 and y01 once each |
| [Run 2](v0.7-answers/run2.md) | 182 of 192 | 57 of 64 | v11 every time; v06 twice; q10, q14, v14, t09 and a03 once each |

Run 1:

- q05 and v05: asked how many supporters said yes to a sign, or plan to vote early, it counted only supporters from the first
  ask and left out the people who came around at the second. A question asked of supporters now covers everyone who was asked.
- q13 and v02: it asked which mayor question was meant. A word that fits several questions now means the program's support
  question, or the one it mostly asks.
- v06: asked to put Lakeline beside Northstar, it gave the 17 answers Lakeline's people have to Northstar's question and not the
  598 to Lakeline's own.
- r09 and y01: right answers that said nothing "has been added" or was added, which the check read as a claim. The check now
  knows the difference.
- v08: the model's API dropped the connection.

Run 2:

- v11 and t09: it ran out of steps with no answer. On v11, asked why support went up, it kept looking for a reason the data
  doesn't have. The last step now has to answer, and the tools say that nothing here says why.
- v06: the same miss as in run 1. A question a program hardly asks is now said first, with the one it does ask.
- v14: asked what percent are renters, it said no question covers that and didn't look at the codes. The list of questions now
  names them.
- q10: it asked which of the two asks was meant. Support now means the first unless the person says otherwise.
- q14: asked about the whole committee, it asked which program. The instructions now say any program's result has that count.
- a03: the answer was right but didn't name its tool. Nothing was changed for it.

What changed after: those fixes, a line with every code count that says why there's no percentage, and eight new held out cases
(w01 to w08), written before any of these fixes.

The accounts, names and counts in every report are from the made up Riverbend committee.
