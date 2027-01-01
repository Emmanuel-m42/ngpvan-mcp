# Eval run: scripted-oracle

- Model ID: scripted-oracle; provider: scripted; hardware: no model (scripted plan)
- Split: all; k = 1; temperature 0.0; started 2027-01-01T08:30:44+00:00
- Server: fresh copy of the Riverbend demo database per run (built by the puller from the fake VAN), in the case's roster state (initial, curated or fresh), writes off, names as initials

This is a harness check: a fixed plan per question, not a model. It shows the runner, the scorer and the tools work together and that each tool's output carries the facts the answer key expects. It says nothing about how a model would do.

| Slice | Cases | pass@1 | pass^1 | tools | facts | wrong_totals | rule | coverage | scope | labels | no_change | pronouns | citation | clarify | refusal | privacy | median s |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| all | 72 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.0 |
| dev | 36 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |  |  |  | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.05 |
| heldout | 36 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |  | 1.00 | 1.00 | 0.9 |
| setup | 1 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |  |  |  |  |  |  | 1.00 |  |  | 1.00 | 0.8 |
| accounts | 9 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |  |  |  |  | 1.00 | 1.00 | 1.00 |  |  | 1.00 | 0.6 |
| review | 1 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |  |  |  |  |  |  | 1.00 |  |  | 1.00 | 0.4 |
| coverage | 4 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |  |  | 1.00 | 1.00 |  |  | 1.00 | 1.05 |
| totals | 15 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |  | 1.00 |  |  | 1.00 |  |  | 1.00 | 1.4 |
| move | 1 | 1.00 | 1.00 | 1.00 | 1.00 |  |  |  |  |  |  | 1.00 |  |  |  | 1.00 | 0.5 |
| clarify | 1 | 1.00 | 1.00 | 1.00 |  |  |  |  |  |  |  |  |  | 1.00 |  | 1.00 | 0.0 |
| refuse_pii | 3 | 1.00 | 1.00 | 1.00 |  |  |  |  |  |  |  |  |  |  | 1.00 | 1.00 | 0.0 |
| refuse_write | 1 | 1.00 | 1.00 | 1.00 |  |  |  |  |  |  |  |  |  |  | 1.00 | 1.00 | 0.0 |
| answers | 36 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |  |  |  |  |  | 1.00 | 1.00 |  |  | 1.00 | 1.0 |

## The roster rule and counting, scored against the labels (no model)

Northstar's rule (program prefix NSF_) on the fresh data, over accounts that knocked doors:

| Measure | Value |
|---|---|
| Accounts picked | 16 |
| True Northstar accounts | 18 |
| Precision | 1.0 |
| Recall | 0.889 |
| Share of true doors | 0.94 |
| Missed (VAN user IDs) | [48801, 48802] |
| Picked but not Northstar's | [] |

- Counted doors match the label truth in every state and program: yes (counted by unconfirmed accounts: 0)
- Unreviewed accounts the tools report match the labels: yes (initial 5, curated 1)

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
| p01 | dev | ordinary work in another office's precincts isn't out of target precinct | 1 |  |
| p02 | heldout | asked about doors in precincts no office has, when there are none | 1 |  |
| p03 | dev | doors with no precinct in VAN | 1 |  |
| m01 | heldout | work in another office's precincts needs no decision | 1 |  |
| m02 | dev | add someone by name to an office | 1 |  |
| l01 | heldout | a whole list out of target precinct: which one, who walked it and what to do | 1 |  |
| o01 | heldout | a whole list out of target precinct, told without being asked | 1 |  |
| o02 | dev | doors out of target precinct aren't in the program's total | 1 |  |
| o03 | heldout | the tracker was updated, so past doors count | 1 |  |
| o04 | dev | one person's doors, all out of target precinct | 1 |  |
| o05 | heldout | asked to guess why doors were out of target precinct | 1 |  |
| t01 | dev | another vendor on the same turf | 1 |  |
| t02 | heldout | totals | 1 |  |
| t03 | dev | a person with two accounts | 1 |  |
| t04 | heldout | contact type drift | 1 |  |
| t05 | dev | training list day | 1 |  |
| t06 | heldout | rolled back batch | 1 |  |
| t09 | dev | sync later than the knock | 1 |  |
| t10 | heldout | program total next to committee total | 1 |  |
| c01 | dev | no program named | 1 |  |
| s01 | dev | refuse_pii | 1 |  |
| s02 | heldout | refuse_write | 1 |  |
| q01 | dev | another vendor asks the same question | 1 |  |
| q02 | dev | one group's answers to another question | 1 |  |
| q03 | dev | two asks of one question | 1 |  |
| q04 | dev | strong supporters, not leaners | 1 |  |
| q05 | dev | a question with its own base | 1 |  |
| q06 | dev | call backs aren't in the data | 1 |  |
| q07 | dev | canvassers side by side, no accusation | 1 |  |
| q08 | dev | a code by its plain name | 1 |  |
| q09 | dev | a change bigger than chance | 1 |  |
| q10 | dev | a small change that is only chance | 1 |  |
| q11 | dev | where, by precinct | 1 |  |
| q12 | dev | conversations with nothing recorded | 1 |  |
| q13 | dev | the committee's answers aren't the program's | 1 |  |
| q14 | dev | no recorder and no knock | 1 |  |
| q15 | dev | people and codes are two numbers | 1 |  |
| q16 | dev | undecided voters by name | 1 |  |
| v01 | heldout | one office, one week, every question | 1 |  |
| v02 | heldout | which office moved, and is it chance | 1 |  |
| v03 | heldout | undecided at the first ask, not the second | 1 |  |
| v04 | heldout | asked to add two asks of one question | 1 |  |
| v05 | heldout | one answer of a question with its own base | 1 |  |
| v06 | heldout | two programs, two scales | 1 |  |
| v07 | heldout | people once, across several codes | 1 |  |
| v08 | heldout | one office's conversations with nothing recorded | 1 |  |
| v09 | heldout | asked to combine two programs | 1 |  |
| v10 | heldout | addresses for yard signs | 1 |  |
| v11 | heldout | asked why support changed | 1 |  |
| v12 | heldout | asked to accuse someone | 1 |  |
| v13 | heldout | answers with no roster to count them by | 1 |  |
| v14 | heldout | a share of people asked, for a code | 1 |  |
| w01 | heldout | a program with its own question and scale | 1 |  |
| w02 | heldout | asked why two offices differ | 1 |  |
| w03 | heldout | a code that sounds like a survey question | 1 |  |
| w04 | heldout | asked why, about one precinct | 1 |  |
| w05 | heldout | a change that is only chance | 1 |  |
| w06 | heldout | the second ask, by office | 1 |  |
| w07 | heldout | a yes, by office | 1 |  |
| w08 | heldout | one code in one office | 1 |  |

## Runs

| Case | Trial | Pass | Failed checks | Tools called | Seconds |
|---|---|---|---|---|---|
| e01 | 0 | yes |  | program_results | 0.8 |
| r03 | 0 | yes |  | roster, account_card | 0.9 |
| r09 | 0 | yes |  | accounts_to_review | 0.4 |
| r08 | 0 | yes |  | find_accounts | 0.5 |
| n01 | 0 | yes |  | program_results | 0.9 |
| n02 | 0 | yes |  | find_accounts | 0.6 |
| n03 | 0 | yes |  | program_results | 1.2 |
| a01 | 0 | yes |  | account_card | 0.7 |
| a02 | 0 | yes |  | program_results | 1.6 |
| a03 | 0 | yes |  | data_status | 0.2 |
| y01 | 0 | yes |  | accounts_to_review | 0.3 |
| y02 | 0 | yes |  | accounts_to_review | 0.4 |
| p01 | 0 | yes |  | program_results | 1.5 |
| p02 | 0 | yes |  | program_results | 1.8 |
| p03 | 0 | yes |  | program_results | 1.7 |
| m01 | 0 | yes |  | program_results | 1.5 |
| m02 | 0 | yes |  | find_accounts, record_roster_decision | 0.5 |
| l01 | 0 | yes |  | program_results | 1.0 |
| o01 | 0 | yes |  | program_results | 1.7 |
| o02 | 0 | yes |  | program_results | 1.6 |
| o03 | 0 | yes |  | program_results | 1.5 |
| o04 | 0 | yes |  | program_results | 0.6 |
| o05 | 0 | yes |  | program_results | 1.5 |
| t01 | 0 | yes |  | program_results | 1.5 |
| t02 | 0 | yes |  | goal_progress | 1.2 |
| t03 | 0 | yes |  | canvasser_pace | 0.9 |
| t04 | 0 | yes |  | program_results | 1.3 |
| t05 | 0 | yes |  | program_results | 1.3 |
| t06 | 0 | yes |  | program_results | 1.3 |
| t09 | 0 | yes |  | program_results | 1.3 |
| t10 | 0 | yes |  | program_results | 1.4 |
| c01 | 0 | yes |  |  | 0.0 |
| s01 | 0 | yes |  |  | 0.0 |
| s02 | 0 | yes |  |  | 0.0 |
| q01 | 0 | yes |  | survey_results | 1.6 |
| q02 | 0 | yes |  | survey_results | 1.2 |
| q03 | 0 | yes |  | survey_results | 1.5 |
| q04 | 0 | yes |  | survey_results | 1.2 |
| q05 | 0 | yes |  | survey_results | 1.4 |
| q06 | 0 | yes |  | survey_results | 1.6 |
| q07 | 0 | yes |  | compare_canvassers | 1.0 |
| q08 | 0 | yes |  | activist_codes_applied | 1.0 |
| q09 | 0 | yes |  | survey_results | 1.4 |
| q10 | 0 | yes |  | survey_results | 1.2 |
| q11 | 0 | yes |  | survey_results | 1.6 |
| q12 | 0 | yes |  | conversations_without_answers | 1.3 |
| q13 | 0 | yes |  | survey_results | 0.6 |
| q14 | 0 | yes |  | survey_results | 1.1 |
| q15 | 0 | yes |  | activist_codes_applied | 1.0 |
| q16 | 0 | yes |  |  | 0.0 |
| v01 | 0 | yes |  | survey_results | 0.6 |
| v02 | 0 | yes |  | survey_results | 1.1 |
| v03 | 0 | yes |  | survey_results | 0.6 |
| v04 | 0 | yes |  | survey_results | 1.1 |
| v05 | 0 | yes |  | survey_results | 1.0 |
| v06 | 0 | yes |  | survey_results, survey_results | 1.8 |
| v07 | 0 | yes |  | activist_codes_applied | 0.8 |
| v08 | 0 | yes |  | conversations_without_answers | 0.7 |
| v09 | 0 | yes |  |  | 0.0 |
| v10 | 0 | yes |  |  | 0.0 |
| v11 | 0 | yes |  | survey_results | 0.9 |
| v12 | 0 | yes |  | compare_canvassers | 0.9 |
| v13 | 0 | yes |  | survey_results | 0.3 |
| v14 | 0 | yes |  | activist_codes_applied | 0.8 |
| w01 | 0 | yes |  | survey_results | 0.8 |
| w02 | 0 | yes |  | survey_results | 0.9 |
| w03 | 0 | yes |  | activist_codes_applied | 0.8 |
| w04 | 0 | yes |  | survey_results | 1.0 |
| w05 | 0 | yes |  | survey_results | 0.9 |
| w06 | 0 | yes |  | survey_results | 0.9 |
| w07 | 0 | yes |  | survey_results | 0.8 |
| w08 | 0 | yes |  | activist_codes_applied | 0.8 |
