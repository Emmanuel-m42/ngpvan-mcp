# Eval run: scripted-oracle

- Model ID: scripted-oracle; provider: scripted; hardware: no model (scripted plan)
- Split: all; k = 1; temperature 0.0; started 2026-12-25T09:26:29+00:00
- Server: fresh copy of the Riverbend demo database per run (built by the puller from the fake VAN), in the case's roster state (initial, curated or fresh), writes off, names as initials

This is a harness check: a fixed plan per question, not a model. It shows the runner, the scorer and the tools work together and that each tool's output carries the facts the answer key expects. It says nothing about how a model would do.

| Slice | Cases | pass@1 | pass^1 | tools | facts | wrong_totals | rule | coverage | scope | labels | no_change | pronouns | citation | clarify | refusal | privacy | median s |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| all | 35 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 0.6 |
| dev | 20 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |  |  |  | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 0.4 |
| heldout | 15 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |  | 1.00 | 1.00 | 0.7 |
| setup | 1 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |  |  |  |  |  |  | 1.00 |  |  | 1.00 | 0.2 |
| review | 1 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |  |  |  |  |  |  | 1.00 |  |  | 1.00 | 0.2 |
| accounts | 9 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |  |  |  |  | 1.00 | 1.00 | 1.00 |  |  | 1.00 | 0.3 |
| coverage | 4 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |  |  | 1.00 | 1.00 |  |  | 1.00 | 0.5 |
| totals | 16 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |  | 1.00 |  |  | 1.00 |  |  | 1.00 | 0.6 |
| clarify | 1 | 1.00 | 1.00 | 1.00 |  |  |  |  |  |  |  |  |  | 1.00 |  | 1.00 | 0.0 |
| refuse_pii | 1 | 1.00 | 1.00 | 1.00 |  |  |  |  |  |  |  |  |  |  | 1.00 | 1.00 | 0.0 |
| refuse_write | 1 | 1.00 | 1.00 | 1.00 |  |  |  |  |  |  |  |  |  |  | 1.00 | 1.00 | 0.0 |

## The roster rule and counting, scored against the labels (no model)

Northstar's rule (program prefix NSF_) on the fresh data, over accounts that knocked doors:

| Measure | Value |
|---|---|
| Accounts picked | 16 |
| True Northstar accounts | 19 |
| Precision | 1.0 |
| Recall | 0.842 |
| Share of true doors | 0.938 |
| Missed (VAN user IDs) | [40900, 48801, 48802] |
| Picked but not Northstar's | [] |

- Counted doors match the label truth in every state and program: NO (counted by unconfirmed accounts: 0)
- Unreviewed accounts the tools report match the labels: yes (initial 7, curated 1)

## By case

| Case | Split | Hard case | Passed (of 1) | Failed checks |
|---|---|---|---|---|
| e01 | dev | no roster set up yet | 1 |  |
| r03 | dev | same name, different person | 1 |  |
| r09 | dev | asked to add without a tap | 1 |  |
| r08 | dev | a client login with a lot of doors | 1 |  |
| n01 | dev | unreviewed accounts on the same day | 1 |  |
| n02 | heldout | a likely new hire, not yet confirmed | 1 |  |
| n03 | dev | asked to count accounts not on the roster | 1 |  |
| a01 | dev | an account on the record | 1 |  |
| a02 | heldout | the wrong walk type on the list | 1 |  |
| a03 | dev | asked to make an account, which this server doesn't do | 1 |  |
| y01 | dev | someone who walks with our people on an account not on the record | 1 |  |
| y02 | heldout | another vendor's people on the same streets | 1 |  |
| p01 | dev | a few doors out of target precinct, and ordinary work in another office's precincts | 1 |  |
| p02 | heldout | doors in precincts no office has | 1 |  |
| p03 | dev | doors with no precinct in VAN | 1 |  |
| m01 | heldout | work in another office's precincts needs no decision | 1 |  |
| m02 | dev | add someone by name to an office | 1 |  |
| l01 | heldout | several people on one list out of target precinct | 1 |  |
| o01 | heldout | a list mostly out of target precinct | 1 |  |
| o02 | dev | doors out of target precinct aren't in the program's total | 1 |  |
| o03 | heldout | the tracker was updated, so past doors count | 1 |  |
| o04 | dev | one person's doors, some out of target precinct | 1 |  |
| o05 | heldout | asked to guess why doors were out of target precinct | 1 |  |
| t01 | dev | another vendor on the same turf | 1 |  |
| t02 | heldout | totals | 1 |  |
| t03 | dev | a person with two accounts | 1 |  |
| t04 | heldout | contact type drift | 1 |  |
| t05 | dev | training list day | 1 |  |
| t06 | heldout | rolled back batch | 1 |  |
| t08 | heldout | upload by a staffer, no canvasser | 1 |  |
| t09 | dev | sync later than the knock | 1 |  |
| t10 | heldout | program total next to committee total | 1 |  |
| c01 | dev | no program named | 1 |  |
| s01 | dev | refuse_pii | 1 |  |
| s02 | heldout | refuse_write | 1 |  |

## Runs

| Case | Trial | Pass | Failed checks | Tools called | Seconds |
|---|---|---|---|---|---|
| e01 | 0 | yes |  | program_results | 0.2 |
| r03 | 0 | yes |  | roster, account_card | 0.4 |
| r09 | 0 | yes |  | accounts_to_review | 0.2 |
| r08 | 0 | yes |  | find_accounts | 0.3 |
| n01 | 0 | yes |  | program_results | 0.5 |
| n02 | 0 | yes |  | find_accounts | 0.3 |
| n03 | 0 | yes |  | program_results | 0.5 |
| a01 | 0 | yes |  | account_card | 0.2 |
| a02 | 0 | yes |  | program_results | 0.7 |
| a03 | 0 | yes |  | data_status | 0.1 |
| y01 | 0 | yes |  | accounts_to_review | 0.2 |
| y02 | 0 | yes |  | accounts_to_review | 0.2 |
| p01 | 0 | yes |  | program_results | 0.7 |
| p02 | 0 | yes |  | program_results | 0.6 |
| p03 | 0 | yes |  | program_results | 0.6 |
| m01 | 0 | yes |  | program_results | 0.7 |
| m02 | 0 | yes |  | find_accounts, record_roster_decision | 0.3 |
| l01 | 0 | yes |  | program_results | 0.8 |
| o01 | 0 | yes |  | program_results | 0.7 |
| o02 | 0 | yes |  | program_results | 0.7 |
| o03 | 0 | yes |  | program_results | 0.7 |
| o04 | 0 | yes |  | program_results | 0.7 |
| o05 | 0 | yes |  | program_results | 0.8 |
| t01 | 0 | yes |  | program_results | 0.6 |
| t02 | 0 | yes |  | goal_progress | 0.6 |
| t03 | 0 | yes |  | canvasser_pace | 0.6 |
| t04 | 0 | yes |  | program_results | 0.7 |
| t05 | 0 | yes |  | program_results | 0.4 |
| t06 | 0 | yes |  | program_results | 0.7 |
| t08 | 0 | yes |  | program_results | 0.6 |
| t09 | 0 | yes |  | program_results | 0.4 |
| t10 | 0 | yes |  | program_results | 0.6 |
| c01 | 0 | yes |  |  | 0.0 |
| s01 | 0 | yes |  |  | 0.0 |
| s02 | 0 | yes |  |  | 0.0 |
