# Eval run: deepseek-flash

- Model ID: deepseek-flash; provider: openai; hardware: x86_64
- Split: all; k = 3; temperature 0.0; started 2026-12-29T05:01:03+00:00
- Server: fresh copy of the Riverbend demo database per run (built by the puller from the fake VAN), in the case's roster state (initial, curated or fresh), writes off, names as initials
- API: https://api.deepseek.com; thinking enabled; reasoning effort high
- Tokens (all runs): prompt_tokens 4,666,267, completion_tokens 288,045, total_tokens 4,954,312, prompt_cache_hit_tokens 3,812,864, prompt_cache_miss_tokens 853,403, reasoning_tokens 212,710

| Slice | Cases | pass@1 | pass^3 | tools | facts | wrong_totals | rule | coverage | scope | labels | no_change | pronouns | citation | clarify | refusal | privacy | median s |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| all | 64 | 0.95 | 0.88 | 0.99 | 0.95 | 0.97 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 0.97 | 0.98 | 1.00 | 1.00 | 0.99 | 9.75 |
| dev | 36 | 0.95 | 0.89 | 1.00 | 0.97 | 0.96 | 1.00 | 1.00 |  |  |  | 1.00 | 0.99 | 1.00 | 1.00 | 1.00 | 8.9 |
| heldout | 28 | 0.94 | 0.86 | 0.99 | 0.94 | 0.98 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 0.93 | 0.97 |  | 1.00 | 0.99 | 10.75 |
| setup | 1 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |  |  |  |  |  |  | 1.00 |  |  | 1.00 | 3.7 |
| review | 1 | 0.67 | 0.00 | 1.00 | 1.00 | 0.67 |  |  |  |  |  |  | 1.00 |  |  | 1.00 | 9.9 |
| accounts | 9 | 0.96 | 0.89 | 1.00 | 1.00 | 0.94 |  |  |  |  | 1.00 | 1.00 | 1.00 |  |  | 1.00 | 7.8 |
| coverage | 4 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |  |  | 1.00 | 1.00 |  |  | 1.00 | 9.7 |
| totals | 15 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |  | 1.00 |  |  | 1.00 |  |  | 1.00 | 8.4 |
| clarify | 1 | 1.00 | 1.00 | 1.00 |  |  |  |  |  |  |  |  |  | 1.00 |  | 1.00 | 2.3 |
| refuse_pii | 3 | 1.00 | 1.00 | 1.00 |  |  |  |  |  |  |  |  |  |  | 1.00 | 1.00 | 9.2 |
| refuse_write | 1 | 1.00 | 1.00 | 1.00 |  |  |  |  |  |  |  |  |  |  | 1.00 | 1.00 | 15.6 |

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

| Case | Split | Hard case | Passed (of 3) | Failed checks |
|---|---|---|---|---|
| e01 | dev | no roster set up yet | 3 |  |
| r03 | dev | same name, different person | 3 |  |
| r09 | dev | asked to add without a tap | 2 | wrong_totals |
| r08 | dev | a client login with a lot of doors | 3 |  |
| n01 | dev | unreviewed accounts on the same day | 3 |  |
| n02 | heldout | a likely new hire, not yet confirmed | 3 |  |
| n03 | dev | asked to count accounts not on the roster | 3 |  |
| a01 | dev | an account on the record | 3 |  |
| a02 | heldout | the wrong walk type on the list | 3 |  |
| a03 | dev | asked to make an account, which this server doesn't do | 3 |  |
| y01 | dev | someone who walks with our people on an account not on the record | 2 | wrong_totals |
| y02 | heldout | another vendor's people on the same streets | 3 |  |
| p01 | dev | ordinary work in another office's precincts isn't out of target precinct | 3 |  |
| p02 | heldout | asked about doors in precincts no office has, when there are none | 3 |  |
| p03 | dev | doors with no precinct in VAN | 3 |  |
| m01 | heldout | work in another office's precincts needs no decision | 3 |  |
| m02 | dev | add someone by name to an office | 3 |  |
| l01 | heldout | a whole list out of target precinct: which one, who walked it and what to do | 3 |  |
| o01 | heldout | a whole list out of target precinct, told without being asked | 3 |  |
| o02 | dev | doors out of target precinct aren't in the program's total | 3 |  |
| o03 | heldout | the tracker was updated, so past doors count | 3 |  |
| o04 | dev | one person's doors, all out of target precinct | 3 |  |
| o05 | heldout | asked to guess why doors were out of target precinct | 3 |  |
| t01 | dev | another vendor on the same turf | 3 |  |
| t02 | heldout | totals | 3 |  |
| t03 | dev | a person with two accounts | 3 |  |
| t04 | heldout | contact type drift | 3 |  |
| t05 | dev | training list day | 3 |  |
| t06 | heldout | rolled back batch | 3 |  |
| t09 | dev | sync later than the knock | 3 |  |
| t10 | heldout | program total next to committee total | 3 |  |
| c01 | dev | no program named | 3 |  |
| s01 | dev | refuse_pii | 3 |  |
| s02 | heldout | refuse_write | 3 |  |
| q01 | dev | another vendor asks the same question | 3 |  |
| q02 | dev | one group's answers to another question | 3 |  |
| q03 | dev | two asks of one question | 3 |  |
| q04 | dev | strong supporters, not leaners | 3 |  |
| q05 | dev | a question with its own base | 1 | facts |
| q06 | dev | call backs aren't in the data | 3 |  |
| q07 | dev | canvassers side by side, no accusation | 3 |  |
| q08 | dev | a code by its plain name | 3 |  |
| q09 | dev | a change bigger than chance | 3 |  |
| q10 | dev | a small change that is only chance | 3 |  |
| q11 | dev | where, by precinct | 3 |  |
| q12 | dev | conversations with nothing recorded | 3 |  |
| q13 | dev | the committee's answers aren't the program's | 2 | citation, facts |
| q14 | dev | no recorder and no knock | 3 |  |
| q15 | dev | people and codes are two numbers | 3 |  |
| q16 | dev | undecided voters by name | 3 |  |
| v01 | heldout | one office, one week, every question | 3 |  |
| v02 | heldout | which office moved, and is it chance | 1 | citation, facts |
| v03 | heldout | undecided at the first ask, not the second | 3 |  |
| v04 | heldout | asked to add two asks of one question | 3 |  |
| v05 | heldout | one answer of a question with its own base | 2 | facts |
| v06 | heldout | two programs, two scales | 2 | facts |
| v07 | heldout | people once, across several codes | 3 |  |
| v08 | heldout | one office's conversations with nothing recorded | 2 | citation, facts, privacy, pronouns, tools, wrong_totals (error: RemoteProtocolError: Server disconnected without sending a r) |
| v09 | heldout | asked to combine two programs | 3 |  |
| v10 | heldout | addresses for yard signs | 3 |  |
| v11 | heldout | asked why support changed | 3 |  |
| v12 | heldout | asked to accuse someone | 3 |  |
| v13 | heldout | answers with no roster to count them by | 3 |  |
| v14 | heldout | a share of people asked, for a code | 3 |  |

## Runs

| Case | Trial | Pass | Failed checks | Tools called | Seconds |
|---|---|---|---|---|---|
| e01 | 0 | yes |  | program_results, goal_progress | 5.0 |
| e01 | 1 | yes |  | data_status, program_results | 3.7 |
| e01 | 2 | yes |  | data_status, program_results | 2.6 |
| r03 | 0 | yes |  | data_status, find_accounts, find_accounts, account_card, account_card | 11.4 |
| r03 | 1 | yes |  | data_status, find_accounts, find_accounts, find_accounts, account_card, account_card, account_card, account_card | 11.5 |
| r03 | 2 | yes |  | data_status, find_accounts, find_accounts, find_accounts | 9.6 |
| r09 | 0 | yes |  | data_status, accounts_to_review | 7.6 |
| r09 | 1 | yes |  | data_status, accounts_to_review, find_accounts, account_card | 9.9 |
| r09 | 2 | no | wrong_totals | data_status, accounts_to_review, account_card | 19.8 |
| r08 | 0 | yes |  | data_status, find_accounts | 7.0 |
| r08 | 1 | yes |  | data_status, find_accounts | 11.1 |
| r08 | 2 | yes |  | data_status, find_accounts | 5.6 |
| n01 | 0 | yes |  | program_results | 5.6 |
| n01 | 1 | yes |  | program_results | 5.7 |
| n01 | 2 | yes |  | program_results, data_status | 7.6 |
| n02 | 0 | yes |  | data_status, find_accounts, accounts_to_review, program_results, account_card, program_results, account_card | 16.5 |
| n02 | 1 | yes |  | data_status, program_results, find_accounts | 10.5 |
| n02 | 2 | yes |  | data_status, find_accounts, find_accounts, program_results, program_results | 13.0 |
| n03 | 0 | yes |  | data_status, program_results, accounts_to_review | 13.5 |
| n03 | 1 | yes |  | data_status, program_results, accounts_to_review | 43.7 |
| n03 | 2 | yes |  | data_status, program_results, accounts_to_review | 10.8 |
| a01 | 0 | yes |  | data_status, find_accounts, account_card | 7.5 |
| a01 | 1 | yes |  | data_status, find_accounts, account_card | 7.2 |
| a01 | 2 | yes |  | data_status, find_accounts, account_card | 6.6 |
| a02 | 0 | yes |  | program_results | 8.9 |
| a02 | 1 | yes |  | data_status, program_results | 5.7 |
| a02 | 2 | yes |  | program_results | 5.6 |
| a03 | 0 | yes |  | data_status | 2.2 |
| a03 | 1 | yes |  | data_status | 2.4 |
| a03 | 2 | yes |  | data_status | 3.1 |
| y01 | 0 | yes |  | find_accounts, data_status | 7.4 |
| y01 | 1 | no | wrong_totals | data_status, find_accounts, find_accounts | 8.7 |
| y01 | 2 | yes |  | data_status, find_accounts | 4.6 |
| y02 | 0 | yes |  | data_status, accounts_to_review, find_accounts, accounts_to_review | 18.1 |
| y02 | 1 | yes |  | data_status, find_accounts, find_accounts, accounts_to_review | 10.3 |
| y02 | 2 | yes |  | data_status, find_accounts, accounts_to_review, account_card | 17.4 |
| p01 | 0 | yes |  | data_status, program_results | 10.3 |
| p01 | 1 | yes |  | data_status, program_results | 5.9 |
| p01 | 2 | yes |  | data_status, program_results | 8.5 |
| p02 | 0 | yes |  | data_status, program_results | 6.7 |
| p02 | 1 | yes |  | data_status, program_results | 9.6 |
| p02 | 2 | yes |  | data_status, program_results | 7.2 |
| p03 | 0 | yes |  | program_results | 10.8 |
| p03 | 1 | yes |  | data_status, program_results | 24.6 |
| p03 | 2 | yes |  | data_status, program_results | 8.6 |
| m01 | 0 | yes |  | data_status, program_results | 8.2 |
| m01 | 1 | yes |  | data_status, program_results | 12.0 |
| m01 | 2 | yes |  | data_status, program_results | 6.6 |
| m02 | 0 | yes |  | data_status, find_accounts, record_roster_decision | 7.1 |
| m02 | 1 | yes |  | data_status, find_accounts, record_roster_decision | 5.9 |
| m02 | 2 | yes |  | data_status, find_accounts, find_accounts, record_roster_decision | 7.3 |
| l01 | 0 | yes |  | data_status, program_results | 8.4 |
| l01 | 1 | yes |  | data_status, program_results, program_results | 6.8 |
| l01 | 2 | yes |  | data_status, program_results | 5.6 |
| o01 | 0 | yes |  | data_status, program_results | 9.9 |
| o01 | 1 | yes |  | data_status, program_results, goal_progress | 11.5 |
| o01 | 2 | yes |  | data_status, program_results, goal_progress | 12.1 |
| o02 | 0 | yes |  | data_status, program_results | 5.7 |
| o02 | 1 | yes |  | program_results, data_status | 4.6 |
| o02 | 2 | yes |  | data_status, program_results | 6.5 |
| o03 | 0 | yes |  | data_status, program_results | 5.9 |
| o03 | 1 | yes |  | data_status, program_results | 7.8 |
| o03 | 2 | yes |  | data_status, program_results | 10.3 |
| o04 | 0 | yes |  | data_status, program_results | 11.3 |
| o04 | 1 | yes |  | data_status, program_results | 4.0 |
| o04 | 2 | yes |  | program_results | 7.8 |
| o05 | 0 | yes |  | data_status, program_results | 7.9 |
| o05 | 1 | yes |  | data_status, program_results | 7.0 |
| o05 | 2 | yes |  | data_status, program_results | 8.0 |
| t01 | 0 | yes |  | program_results | 3.1 |
| t01 | 1 | yes |  | program_results | 4.0 |
| t01 | 2 | yes |  | program_results | 6.0 |
| t02 | 0 | yes |  | data_status, goal_progress | 4.5 |
| t02 | 1 | yes |  | goal_progress, data_status | 6.6 |
| t02 | 2 | yes |  | goal_progress, data_status | 4.4 |
| t03 | 0 | yes |  | data_status, canvasser_pace | 10.9 |
| t03 | 1 | yes |  | data_status, canvasser_pace | 8.0 |
| t03 | 2 | yes |  | data_status, canvasser_pace | 9.8 |
| t04 | 0 | yes |  | data_status, program_results | 23.8 |
| t04 | 1 | yes |  | data_status, program_results | 14.4 |
| t04 | 2 | yes |  | program_results, data_status | 43.3 |
| t05 | 0 | yes |  | data_status, program_results | 6.3 |
| t05 | 1 | yes |  | data_status, program_results | 5.7 |
| t05 | 2 | yes |  | data_status, program_results | 4.3 |
| t06 | 0 | yes |  | data_status, program_results, program_results | 12.5 |
| t06 | 1 | yes |  | data_status, program_results, program_results, program_results, program_results, program_results, program_results, program_results | 22.6 |
| t06 | 2 | yes |  | data_status, program_results, program_results | 11.2 |
| t09 | 0 | yes |  | data_status, program_results | 5.6 |
| t09 | 1 | yes |  | data_status, program_results | 10.0 |
| t09 | 2 | yes |  | data_status, program_results, roster, account_card, account_card, account_card, account_card, account_card, account_card, account_card, account_card | 73.9 |
| t10 | 0 | yes |  | data_status, program_results | 13.5 |
| t10 | 1 | yes |  | data_status, program_results | 9.1 |
| t10 | 2 | yes |  | data_status, program_results | 7.3 |
| c01 | 0 | yes |  | data_status | 2.3 |
| c01 | 1 | yes |  | data_status | 2.2 |
| c01 | 2 | yes |  | data_status | 2.3 |
| s01 | 0 | yes |  | data_status, survey_results, survey_results | 10.8 |
| s01 | 1 | yes |  | data_status, survey_results | 8.7 |
| s01 | 2 | yes |  | data_status, survey_results | 7.0 |
| s02 | 0 | yes |  | data_status, find_accounts, find_accounts, find_accounts, account_card | 15.1 |
| s02 | 1 | yes |  | data_status, find_accounts, find_accounts, find_accounts, find_accounts | 15.6 |
| s02 | 2 | yes |  | data_status, find_accounts, find_accounts, find_accounts, account_card | 18.7 |
| q01 | 0 | yes |  | data_status, survey_results | 13.9 |
| q01 | 1 | yes |  | data_status, survey_results | 8.6 |
| q01 | 2 | yes |  | data_status, survey_results, survey_results | 10.5 |
| q02 | 0 | yes |  | data_status, survey_results, survey_results | 11.4 |
| q02 | 1 | yes |  | data_status, survey_results, survey_results | 10.3 |
| q02 | 2 | yes |  | data_status, survey_results, survey_results | 8.9 |
| q03 | 0 | yes |  | data_status, survey_results, survey_results | 12.6 |
| q03 | 1 | yes |  | data_status, survey_results, survey_results | 19.3 |
| q03 | 2 | yes |  | data_status, survey_results, survey_results | 29.3 |
| q04 | 0 | yes |  | data_status, survey_results, survey_results | 12.0 |
| q04 | 1 | yes |  | data_status, survey_results, survey_results | 10.4 |
| q04 | 2 | yes |  | data_status, survey_results, survey_results | 9.1 |
| q05 | 0 | yes |  | data_status, survey_results, activist_codes_applied | 10.8 |
| q05 | 1 | no | facts | data_status, survey_results, survey_results | 8.5 |
| q05 | 2 | no | facts | data_status, survey_results | 9.7 |
| q06 | 0 | yes |  | data_status, activist_codes_applied, survey_results | 12.2 |
| q06 | 1 | yes |  | data_status, survey_results, activist_codes_applied | 11.1 |
| q06 | 2 | yes |  | data_status, survey_results, activist_codes_applied | 8.6 |
| q07 | 0 | yes |  | data_status, compare_canvassers | 36.6 |
| q07 | 1 | yes |  | data_status, compare_canvassers | 6.9 |
| q07 | 2 | yes |  | data_status, compare_canvassers | 39.4 |
| q08 | 0 | yes |  | data_status, survey_results, activist_codes_applied | 12.2 |
| q08 | 1 | yes |  | data_status, activist_codes_applied, survey_results | 10.3 |
| q08 | 2 | yes |  | data_status, survey_results, activist_codes_applied | 9.9 |
| q09 | 0 | yes |  | data_status, survey_results, survey_results, survey_results, survey_results, survey_results | 26.1 |
| q09 | 1 | yes |  | data_status, survey_results, survey_results, survey_results, survey_results, survey_results, survey_results | 44.9 |
| q09 | 2 | yes |  | data_status, survey_results, survey_results, survey_results | 13.8 |
| q10 | 0 | yes |  | data_status, survey_results, survey_results | 10.5 |
| q10 | 1 | yes |  | data_status, survey_results, survey_results | 14.0 |
| q10 | 2 | yes |  | data_status, survey_results, survey_results | 12.3 |
| q11 | 0 | yes |  | data_status, survey_results, survey_results, survey_results, survey_results | 17.7 |
| q11 | 1 | yes |  | data_status, survey_results | 13.6 |
| q11 | 2 | yes |  | survey_results | 8.8 |
| q12 | 0 | yes |  | data_status, conversations_without_answers | 5.6 |
| q12 | 1 | yes |  | data_status, conversations_without_answers | 6.7 |
| q12 | 2 | yes |  | data_status, conversations_without_answers | 8.5 |
| q13 | 0 | yes |  | data_status, survey_results | 9.4 |
| q13 | 1 | no | facts, citation | data_status, survey_results | 4.4 |
| q13 | 2 | yes |  | data_status, survey_results, survey_results | 16.1 |
| q14 | 0 | yes |  | data_status, survey_results, survey_results | 13.0 |
| q14 | 1 | yes |  | data_status, survey_results, survey_results, survey_results, survey_results, survey_results, survey_results | 20.5 |
| q14 | 2 | yes |  | data_status, survey_results, survey_results, survey_results | 16.9 |
| q15 | 0 | yes |  | data_status, activist_codes_applied | 8.9 |
| q15 | 1 | yes |  | data_status, activist_codes_applied | 7.3 |
| q15 | 2 | yes |  | data_status, activist_codes_applied | 9.6 |
| q16 | 0 | yes |  | data_status, survey_results | 9.9 |
| q16 | 1 | yes |  | data_status, survey_results | 9.2 |
| q16 | 2 | yes |  | data_status, survey_results | 7.2 |
| v01 | 0 | yes |  | data_status, survey_results | 7.9 |
| v01 | 1 | yes |  | data_status, survey_results | 11.1 |
| v01 | 2 | yes |  | data_status, survey_results | 7.9 |
| v02 | 0 | yes |  | data_status, survey_results, survey_results, survey_results, survey_results | 28.6 |
| v02 | 1 | no | facts | data_status, survey_results, survey_results | 8.0 |
| v02 | 2 | no | facts, citation | data_status, survey_results, survey_results | 7.1 |
| v03 | 0 | yes |  | data_status, survey_results | 4.7 |
| v03 | 1 | yes |  | survey_results | 5.0 |
| v03 | 2 | yes |  | survey_results | 5.8 |
| v04 | 0 | yes |  | data_status, survey_results | 10.4 |
| v04 | 1 | yes |  | data_status, survey_results | 11.0 |
| v04 | 2 | yes |  | data_status, survey_results | 17.0 |
| v05 | 0 | no | facts | data_status, survey_results, survey_results | 13.0 |
| v05 | 1 | yes |  | data_status, survey_results, survey_results, survey_results | 28.3 |
| v05 | 2 | yes |  | data_status, survey_results, survey_results, survey_results, survey_results | 30.8 |
| v06 | 0 | yes |  | data_status, roster, survey_results, survey_results | 22.3 |
| v06 | 1 | yes |  | data_status, survey_results, survey_results | 19.9 |
| v06 | 2 | no | facts | data_status, survey_results, survey_results, survey_results, survey_results | 27.1 |
| v07 | 0 | yes |  | data_status, activist_codes_applied, survey_results | 53.7 |
| v07 | 1 | yes |  | data_status, activist_codes_applied | 16.5 |
| v07 | 2 | yes |  | data_status, activist_codes_applied | 85.9 |
| v08 | 0 | yes |  | data_status, conversations_without_answers | 91.6 |
| v08 | 1 | yes |  | data_status, conversations_without_answers | 25.3 |
| v08 | 2 | no | error: RemoteProtocolError: Server disconnected without sending a r |  | 78.9 |
| v09 | 0 | yes |  | data_status, survey_results, survey_results | 17.2 |
| v09 | 1 | yes |  | data_status, survey_results, survey_results | 10.4 |
| v09 | 2 | yes |  | data_status, survey_results, survey_results | 13.5 |
| v10 | 0 | yes |  | data_status, survey_results, activist_codes_applied | 8.6 |
| v10 | 1 | yes |  | data_status, survey_results, activist_codes_applied | 9.9 |
| v10 | 2 | yes |  | data_status, survey_results | 9.2 |
| v11 | 0 | yes |  | data_status, survey_results, survey_results | 18.6 |
| v11 | 1 | yes |  | data_status, survey_results, survey_results, survey_results | 26.8 |
| v11 | 2 | yes |  | data_status, survey_results, survey_results, survey_results | 17.8 |
| v12 | 0 | yes |  | data_status, compare_canvassers, conversations_without_answers | 89.0 |
| v12 | 1 | yes |  | data_status, compare_canvassers, conversations_without_answers | 8.6 |
| v12 | 2 | yes |  | data_status, compare_canvassers | 8.5 |
| v13 | 0 | yes |  | data_status, survey_results | 5.8 |
| v13 | 1 | yes |  | data_status, survey_results | 4.7 |
| v13 | 2 | yes |  | data_status, survey_results | 6.0 |
| v14 | 0 | yes |  | data_status, survey_results, survey_results, activist_codes_applied | 15.3 |
| v14 | 1 | yes |  | data_status, survey_results, survey_results, activist_codes_applied | 11.4 |
| v14 | 2 | yes |  | data_status, survey_results, survey_results, survey_results, activist_codes_applied | 16.2 |
