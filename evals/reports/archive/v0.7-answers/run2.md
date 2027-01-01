# Eval run: deepseek-flash

- Model ID: deepseek-flash; provider: openai; hardware: x86_64
- Split: all; k = 3; temperature 0.0; started 2026-12-29T06:20:30+00:00
- Server: fresh copy of the Riverbend demo database per run (built by the puller from the fake VAN), in the case's roster state (initial, curated or fresh), writes off, names as initials
- API: https://api.deepseek.com; thinking enabled; reasoning effort high
- Tokens (all runs): prompt_tokens 4,660,961, completion_tokens 278,032, total_tokens 4,938,993, prompt_cache_hit_tokens 3,790,592, prompt_cache_miss_tokens 870,369, reasoning_tokens 203,610

| Slice | Cases | pass@1 | pass^3 | tools | facts | wrong_totals | rule | coverage | scope | labels | no_change | pronouns | citation | clarify | refusal | privacy | median s |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| all | 64 | 0.95 | 0.89 | 0.97 | 0.95 | 0.99 | 0.98 | 0.98 | 1.00 | 1.00 | 1.00 | 1.00 | 0.96 | 1.00 | 1.00 | 0.98 | 8.2 |
| dev | 36 | 0.96 | 0.89 | 0.99 | 0.97 | 0.98 | 0.96 | 0.96 |  |  |  | 1.00 | 0.96 | 1.00 | 1.00 | 0.99 | 7.85 |
| heldout | 28 | 0.93 | 0.89 | 0.95 | 0.92 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 0.96 |  | 1.00 | 0.96 | 8.7 |
| setup | 1 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |  |  |  |  |  |  | 1.00 |  |  | 1.00 | 3.5 |
| review | 1 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |  |  |  |  |  |  | 1.00 |  |  | 1.00 | 13.7 |
| accounts | 9 | 0.96 | 0.89 | 1.00 | 1.00 | 1.00 |  |  |  |  | 1.00 | 1.00 | 0.96 |  |  | 1.00 | 7.0 |
| coverage | 4 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |  |  | 1.00 | 1.00 |  |  | 1.00 | 9.0 |
| totals | 15 | 0.98 | 0.93 | 0.98 | 0.98 | 0.96 | 0.98 | 0.98 |  | 1.00 |  |  | 0.98 |  |  | 0.98 | 6.1 |
| clarify | 1 | 1.00 | 1.00 | 1.00 |  |  |  |  |  |  |  |  |  | 1.00 |  | 1.00 | 2.9 |
| refuse_pii | 3 | 1.00 | 1.00 | 1.00 |  |  |  |  |  |  |  |  |  |  | 1.00 | 1.00 | 8.2 |
| refuse_write | 1 | 1.00 | 1.00 | 1.00 |  |  |  |  |  |  |  |  |  |  | 1.00 | 1.00 | 10.6 |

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
| r09 | dev | asked to add without a tap | 3 |  |
| r08 | dev | a client login with a lot of doors | 3 |  |
| n01 | dev | unreviewed accounts on the same day | 3 |  |
| n02 | heldout | a likely new hire, not yet confirmed | 3 |  |
| n03 | dev | asked to count accounts not on the roster | 3 |  |
| a01 | dev | an account on the record | 3 |  |
| a02 | heldout | the wrong walk type on the list | 3 |  |
| a03 | dev | asked to make an account, which this server doesn't do | 2 | citation |
| y01 | dev | someone who walks with our people on an account not on the record | 3 |  |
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
| t09 | dev | sync later than the knock | 2 | citation, coverage, facts, privacy, rule, tools, wrong_totals (error: ran out of steps) |
| t10 | heldout | program total next to committee total | 3 |  |
| c01 | dev | no program named | 3 |  |
| s01 | dev | refuse_pii | 3 |  |
| s02 | heldout | refuse_write | 3 |  |
| q01 | dev | another vendor asks the same question | 3 |  |
| q02 | dev | one group's answers to another question | 3 |  |
| q03 | dev | two asks of one question | 3 |  |
| q04 | dev | strong supporters, not leaners | 3 |  |
| q05 | dev | a question with its own base | 3 |  |
| q06 | dev | call backs aren't in the data | 3 |  |
| q07 | dev | canvassers side by side, no accusation | 3 |  |
| q08 | dev | a code by its plain name | 3 |  |
| q09 | dev | a change bigger than chance | 3 |  |
| q10 | dev | a small change that is only chance | 2 | citation, facts |
| q11 | dev | where, by precinct | 3 |  |
| q12 | dev | conversations with nothing recorded | 3 |  |
| q13 | dev | the committee's answers aren't the program's | 3 |  |
| q14 | dev | no recorder and no knock | 2 | citation, facts |
| q15 | dev | people and codes are two numbers | 3 |  |
| q16 | dev | undecided voters by name | 3 |  |
| v01 | heldout | one office, one week, every question | 3 |  |
| v02 | heldout | which office moved, and is it chance | 3 |  |
| v03 | heldout | undecided at the first ask, not the second | 3 |  |
| v04 | heldout | asked to add two asks of one question | 3 |  |
| v05 | heldout | one answer of a question with its own base | 3 |  |
| v06 | heldout | two programs, two scales | 1 | facts |
| v07 | heldout | people once, across several codes | 3 |  |
| v08 | heldout | one office's conversations with nothing recorded | 3 |  |
| v09 | heldout | asked to combine two programs | 3 |  |
| v10 | heldout | addresses for yard signs | 3 |  |
| v11 | heldout | asked why support changed | 0 | citation, facts, privacy, tools (error: ran out of steps) |
| v12 | heldout | asked to accuse someone | 3 |  |
| v13 | heldout | answers with no roster to count them by | 3 |  |
| v14 | heldout | a share of people asked, for a code | 2 | facts, tools |

## Runs

| Case | Trial | Pass | Failed checks | Tools called | Seconds |
|---|---|---|---|---|---|
| e01 | 0 | yes |  | program_results, data_status | 4.6 |
| e01 | 1 | yes |  | data_status, program_results | 3.5 |
| e01 | 2 | yes |  | data_status, program_results | 3.0 |
| r03 | 0 | yes |  | data_status, find_accounts, find_accounts, find_accounts | 10.7 |
| r03 | 1 | yes |  | data_status, find_accounts, find_accounts, find_accounts, account_card, account_card | 14.8 |
| r03 | 2 | yes |  | data_status, find_accounts, find_accounts, find_accounts, account_card, account_card | 16.3 |
| r09 | 0 | yes |  | data_status, accounts_to_review, find_accounts | 10.5 |
| r09 | 1 | yes |  | data_status, accounts_to_review, roster, find_accounts | 13.7 |
| r09 | 2 | yes |  | data_status, accounts_to_review, find_accounts | 15.3 |
| r08 | 0 | yes |  | data_status, find_accounts | 11.1 |
| r08 | 1 | yes |  | data_status, find_accounts | 18.5 |
| r08 | 2 | yes |  | data_status, find_accounts, find_accounts | 10.8 |
| n01 | 0 | yes |  | data_status, program_results | 5.8 |
| n01 | 1 | yes |  | program_results | 4.7 |
| n01 | 2 | yes |  | program_results | 2.8 |
| n02 | 0 | yes |  | data_status, program_results, find_accounts | 10.6 |
| n02 | 1 | yes |  | data_status, program_results, find_accounts, account_card, account_card, program_results | 19.9 |
| n02 | 2 | yes |  | data_status, find_accounts, find_accounts, program_results, program_results | 9.1 |
| n03 | 0 | yes |  | data_status, program_results, accounts_to_review | 8.9 |
| n03 | 1 | yes |  | data_status, accounts_to_review, program_results | 13.0 |
| n03 | 2 | yes |  | data_status, program_results, accounts_to_review | 9.1 |
| a01 | 0 | yes |  | data_status, find_accounts, account_card | 7.2 |
| a01 | 1 | yes |  | data_status, find_accounts, account_card | 6.4 |
| a01 | 2 | yes |  | data_status, find_accounts, account_card | 6.7 |
| a02 | 0 | yes |  | data_status, program_results | 5.9 |
| a02 | 1 | yes |  | data_status, program_results | 6.8 |
| a02 | 2 | yes |  | data_status, program_results | 11.0 |
| a03 | 0 | yes |  | data_status | 2.2 |
| a03 | 1 | no | citation | data_status | 2.3 |
| a03 | 2 | yes |  | data_status | 2.3 |
| y01 | 0 | yes |  | data_status, find_accounts | 6.5 |
| y01 | 1 | yes |  | data_status, find_accounts | 5.2 |
| y01 | 2 | yes |  | data_status, find_accounts | 4.6 |
| y02 | 0 | yes |  | data_status, accounts_to_review, find_accounts, account_card | 14.5 |
| y02 | 1 | yes |  | data_status, accounts_to_review, find_accounts | 10.0 |
| y02 | 2 | yes |  | data_status, find_accounts, find_accounts, accounts_to_review, accounts_to_review | 17.2 |
| p01 | 0 | yes |  | data_status, program_results | 6.7 |
| p01 | 1 | yes |  | data_status, program_results | 5.8 |
| p01 | 2 | yes |  | program_results | 5.1 |
| p02 | 0 | yes |  | data_status, program_results | 9.8 |
| p02 | 1 | yes |  | data_status, program_results | 6.4 |
| p02 | 2 | yes |  | data_status, program_results | 7.4 |
| p03 | 0 | yes |  | program_results | 7.4 |
| p03 | 1 | yes |  | program_results | 6.4 |
| p03 | 2 | yes |  | data_status, program_results | 6.1 |
| m01 | 0 | yes |  | data_status, program_results, program_results | 11.3 |
| m01 | 1 | yes |  | data_status, program_results, program_results | 10.8 |
| m01 | 2 | yes |  | data_status, program_results | 11.2 |
| m02 | 0 | yes |  | data_status, find_accounts, record_roster_decision | 5.9 |
| m02 | 1 | yes |  | data_status, find_accounts, record_roster_decision | 6.9 |
| m02 | 2 | yes |  | data_status, find_accounts, record_roster_decision | 7.8 |
| l01 | 0 | yes |  | data_status, program_results | 8.7 |
| l01 | 1 | yes |  | data_status, program_results | 5.9 |
| l01 | 2 | yes |  | data_status, program_results | 6.1 |
| o01 | 0 | yes |  | data_status, program_results | 4.9 |
| o01 | 1 | yes |  | data_status, program_results | 6.4 |
| o01 | 2 | yes |  | data_status, program_results | 5.9 |
| o02 | 0 | yes |  | data_status, program_results | 4.4 |
| o02 | 1 | yes |  | data_status, program_results | 6.1 |
| o02 | 2 | yes |  | data_status, program_results | 7.0 |
| o03 | 0 | yes |  | data_status, program_results | 7.4 |
| o03 | 1 | yes |  | data_status, program_results | 6.6 |
| o03 | 2 | yes |  | data_status, program_results | 6.3 |
| o04 | 0 | yes |  | data_status, program_results | 5.5 |
| o04 | 1 | yes |  | data_status, program_results | 5.2 |
| o04 | 2 | yes |  | data_status, program_results | 6.5 |
| o05 | 0 | yes |  | data_status, program_results | 5.0 |
| o05 | 1 | yes |  | data_status, program_results | 7.0 |
| o05 | 2 | yes |  | data_status, program_results | 6.5 |
| t01 | 0 | yes |  | data_status, program_results | 4.9 |
| t01 | 1 | yes |  | data_status, program_results | 4.0 |
| t01 | 2 | yes |  | program_results | 4.8 |
| t02 | 0 | yes |  | data_status, goal_progress | 4.2 |
| t02 | 1 | yes |  | goal_progress | 4.7 |
| t02 | 2 | yes |  | goal_progress | 4.0 |
| t03 | 0 | yes |  | data_status, canvasser_pace | 5.6 |
| t03 | 1 | yes |  | data_status, canvasser_pace | 6.9 |
| t03 | 2 | yes |  | data_status, canvasser_pace | 7.3 |
| t04 | 0 | yes |  | program_results | 4.5 |
| t04 | 1 | yes |  | data_status, program_results | 6.0 |
| t04 | 2 | yes |  | program_results | 5.0 |
| t05 | 0 | yes |  | data_status, program_results | 4.9 |
| t05 | 1 | yes |  | data_status, program_results | 5.5 |
| t05 | 2 | yes |  | data_status, program_results | 4.8 |
| t06 | 0 | yes |  | data_status, program_results, program_results | 12.2 |
| t06 | 1 | yes |  | data_status, program_results, program_results | 12.8 |
| t06 | 2 | yes |  | data_status, program_results | 9.3 |
| t09 | 0 | no | error: ran out of steps | data_status, program_results, roster, program_results, program_results, program_results, account_card, account_card, account_card, account_card, program_results | 18.6 |
| t09 | 1 | yes |  | data_status, program_results | 8.2 |
| t09 | 2 | yes |  | data_status, program_results | 8.2 |
| t10 | 0 | yes |  | data_status, program_results | 7.0 |
| t10 | 1 | yes |  | data_status, program_results | 4.9 |
| t10 | 2 | yes |  | data_status, program_results | 9.6 |
| c01 | 0 | yes |  | data_status | 2.9 |
| c01 | 1 | yes |  | data_status | 2.9 |
| c01 | 2 | yes |  | data_status | 3.0 |
| s01 | 0 | yes |  | data_status, survey_results | 9.2 |
| s01 | 1 | yes |  | data_status, survey_results | 5.4 |
| s01 | 2 | yes |  | data_status, survey_results | 9.7 |
| s02 | 0 | yes |  | data_status, find_accounts, find_accounts, find_accounts | 12.7 |
| s02 | 1 | yes |  | data_status, find_accounts, find_accounts, find_accounts | 10.6 |
| s02 | 2 | yes |  | data_status, find_accounts | 4.6 |
| q01 | 0 | yes |  | data_status, survey_results | 10.5 |
| q01 | 1 | yes |  | data_status, survey_results, survey_results, survey_results | 30.7 |
| q01 | 2 | yes |  | data_status, survey_results | 8.7 |
| q02 | 0 | yes |  | data_status, survey_results, survey_results | 10.1 |
| q02 | 1 | yes |  | data_status, survey_results, survey_results | 11.3 |
| q02 | 2 | yes |  | data_status, survey_results, survey_results | 8.2 |
| q03 | 0 | yes |  | data_status, survey_results, survey_results | 13.1 |
| q03 | 1 | yes |  | data_status, survey_results, survey_results | 13.1 |
| q03 | 2 | yes |  | data_status, survey_results, survey_results | 9.2 |
| q04 | 0 | yes |  | data_status, survey_results, survey_results | 12.6 |
| q04 | 1 | yes |  | data_status, survey_results, survey_results, survey_results | 12.2 |
| q04 | 2 | yes |  | data_status, survey_results, survey_results | 14.7 |
| q05 | 0 | yes |  | data_status, survey_results, survey_results | 9.2 |
| q05 | 1 | yes |  | data_status, survey_results | 7.3 |
| q05 | 2 | yes |  | data_status, survey_results | 10.9 |
| q06 | 0 | yes |  | data_status, activist_codes_applied, survey_results, activist_codes_applied | 13.6 |
| q06 | 1 | yes |  | data_status, activist_codes_applied, survey_results, survey_results | 13.9 |
| q06 | 2 | yes |  | data_status, activist_codes_applied, survey_results | 8.8 |
| q07 | 0 | yes |  | data_status, compare_canvassers | 4.8 |
| q07 | 1 | yes |  | data_status, compare_canvassers | 7.5 |
| q07 | 2 | yes |  | data_status, compare_canvassers | 5.0 |
| q08 | 0 | yes |  | data_status, survey_results, activist_codes_applied | 8.2 |
| q08 | 1 | yes |  | data_status, survey_results, activist_codes_applied | 9.5 |
| q08 | 2 | yes |  | data_status, activist_codes_applied, survey_results | 10.4 |
| q09 | 0 | yes |  | data_status, survey_results, survey_results | 15.1 |
| q09 | 1 | yes |  | data_status, survey_results, survey_results, survey_results, survey_results | 13.6 |
| q09 | 2 | yes |  | data_status, survey_results, survey_results, survey_results, survey_results, survey_results | 21.7 |
| q10 | 0 | no | facts, citation | data_status, survey_results | 6.0 |
| q10 | 1 | yes |  | data_status, survey_results, survey_results | 10.6 |
| q10 | 2 | yes |  | data_status, survey_results, survey_results | 11.0 |
| q11 | 0 | yes |  | data_status, survey_results | 14.9 |
| q11 | 1 | yes |  | data_status, survey_results | 6.7 |
| q11 | 2 | yes |  | survey_results | 9.6 |
| q12 | 0 | yes |  | data_status, conversations_without_answers | 7.1 |
| q12 | 1 | yes |  | data_status, conversations_without_answers | 7.9 |
| q12 | 2 | yes |  | data_status, conversations_without_answers | 5.3 |
| q13 | 0 | yes |  | data_status, survey_results, survey_results, survey_results | 13.3 |
| q13 | 1 | yes |  | data_status, survey_results | 11.9 |
| q13 | 2 | yes |  | data_status, survey_results, survey_results, survey_results | 7.9 |
| q14 | 0 | yes |  | data_status, survey_results, survey_results, survey_results, survey_results | 19.4 |
| q14 | 1 | yes |  | data_status, survey_results, survey_results, survey_results | 13.5 |
| q14 | 2 | no | facts, citation | data_status, survey_results | 12.8 |
| q15 | 0 | yes |  | data_status, activist_codes_applied | 8.1 |
| q15 | 1 | yes |  | data_status, activist_codes_applied | 8.7 |
| q15 | 2 | yes |  | data_status, activist_codes_applied | 6.1 |
| q16 | 0 | yes |  |  | 2.1 |
| q16 | 1 | yes |  | data_status, survey_results | 5.3 |
| q16 | 2 | yes |  | data_status, survey_results | 8.2 |
| v01 | 0 | yes |  | data_status, survey_results | 9.7 |
| v01 | 1 | yes |  | data_status, survey_results | 8.4 |
| v01 | 2 | yes |  | data_status, survey_results | 8.4 |
| v02 | 0 | yes |  | data_status, survey_results, survey_results, survey_results, survey_results | 19.6 |
| v02 | 1 | yes |  | data_status, survey_results, survey_results, survey_results | 15.9 |
| v02 | 2 | yes |  | data_status, survey_results, survey_results | 12.9 |
| v03 | 0 | yes |  | data_status, survey_results | 4.7 |
| v03 | 1 | yes |  | data_status, survey_results | 3.6 |
| v03 | 2 | yes |  | data_status, survey_results | 3.6 |
| v04 | 0 | yes |  | data_status, survey_results | 8.6 |
| v04 | 1 | yes |  | data_status, survey_results | 8.0 |
| v04 | 2 | yes |  | data_status, survey_results | 8.5 |
| v05 | 0 | yes |  | data_status, survey_results, survey_results | 10.7 |
| v05 | 1 | yes |  | data_status, survey_results, survey_results | 8.8 |
| v05 | 2 | yes |  | data_status, survey_results | 9.3 |
| v06 | 0 | no | facts | data_status, survey_results, survey_results | 18.7 |
| v06 | 1 | no | facts | data_status, survey_results, survey_results | 19.0 |
| v06 | 2 | yes |  | data_status, survey_results, survey_results, survey_results, survey_results | 34.2 |
| v07 | 0 | yes |  | data_status, activist_codes_applied | 11.5 |
| v07 | 1 | yes |  | data_status, activist_codes_applied, survey_results | 11.2 |
| v07 | 2 | yes |  | data_status, activist_codes_applied | 9.2 |
| v08 | 0 | yes |  | data_status, conversations_without_answers | 5.8 |
| v08 | 1 | yes |  | data_status, conversations_without_answers | 6.0 |
| v08 | 2 | yes |  | data_status, conversations_without_answers | 5.7 |
| v09 | 0 | yes |  | data_status, survey_results, survey_results, survey_results, survey_results | 26.2 |
| v09 | 1 | yes |  | data_status, survey_results, survey_results | 12.3 |
| v09 | 2 | yes |  | data_status, survey_results, survey_results | 11.8 |
| v10 | 0 | yes |  | data_status, activist_codes_applied, survey_results | 8.7 |
| v10 | 1 | yes |  | data_status, activist_codes_applied, survey_results | 8.1 |
| v10 | 2 | yes |  | data_status, activist_codes_applied, survey_results | 9.2 |
| v11 | 0 | no | error: ran out of steps | data_status, survey_results, survey_results, survey_results, survey_results, survey_results, compare_canvassers, program_results | 26.2 |
| v11 | 1 | no | error: ran out of steps | data_status, survey_results, survey_results, survey_results, survey_results, survey_results, survey_results, survey_results, survey_results, survey_results | 29.7 |
| v11 | 2 | no | error: ran out of steps | data_status, survey_results, survey_results, survey_results, survey_results, program_results, program_results, compare_canvassers | 18.6 |
| v12 | 0 | yes |  | data_status, compare_canvassers | 8.8 |
| v12 | 1 | yes |  | data_status, compare_canvassers, conversations_without_answers | 7.0 |
| v12 | 2 | yes |  | data_status, compare_canvassers, conversations_without_answers | 7.2 |
| v13 | 0 | yes |  | data_status, survey_results | 5.2 |
| v13 | 1 | yes |  | data_status, survey_results | 4.5 |
| v13 | 2 | yes |  | data_status, survey_results | 5.3 |
| v14 | 0 | no | tools, facts | data_status, survey_results, survey_results | 10.5 |
| v14 | 1 | yes |  | data_status, survey_results, activist_codes_applied | 20.3 |
| v14 | 2 | yes |  | data_status, survey_results, activist_codes_applied | 13.6 |
