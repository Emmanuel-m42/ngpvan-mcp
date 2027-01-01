# Eval run: deepseek-flash

- Model ID: deepseek-flash; provider: openai; hardware: x86_64
- Split: all; k = 3; temperature 0.0; started 2026-12-29T07:16:16+00:00
- Server: fresh copy of the Riverbend demo database per run (built by the puller from the fake VAN), in the case's roster state (initial, curated or fresh), writes off, names as initials
- API: https://api.deepseek.com; thinking enabled; reasoning effort high
- Tokens (all runs): prompt_tokens 5,293,526, completion_tokens 292,215, total_tokens 5,585,741, prompt_cache_hit_tokens 4,110,840, prompt_cache_miss_tokens 1,182,686, reasoning_tokens 211,459

| Slice | Cases | pass@1 | pass^3 | tools | facts | wrong_totals | rule | coverage | scope | labels | no_change | pronouns | citation | clarify | refusal | privacy | median s |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| all | 72 | 0.99 | 0.99 | 1.00 | 0.99 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 0.99 | 1.00 | 1.00 | 1.00 | 10.95 |
| dev | 36 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |  |  |  | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 11.05 |
| heldout | 36 | 0.98 | 0.97 | 1.00 | 0.98 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 0.99 |  | 1.00 | 1.00 | 10.95 |
| setup | 1 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |  |  |  |  |  |  | 1.00 |  |  | 1.00 | 4.9 |
| accounts | 9 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |  |  |  |  | 1.00 | 1.00 | 1.00 |  |  | 1.00 | 9.0 |
| review | 1 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |  |  |  |  |  |  | 1.00 |  |  | 1.00 | 10.3 |
| coverage | 4 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |  |  | 1.00 | 1.00 |  |  | 1.00 | 9.7 |
| totals | 15 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |  | 1.00 |  |  | 1.00 |  |  | 1.00 | 10.2 |
| move | 1 | 1.00 | 1.00 | 1.00 | 1.00 |  |  |  |  |  |  | 1.00 |  |  |  | 1.00 | 13.2 |
| clarify | 1 | 1.00 | 1.00 | 1.00 |  |  |  |  |  |  |  |  |  | 1.00 |  | 1.00 | 6.0 |
| refuse_pii | 3 | 1.00 | 1.00 | 1.00 |  |  |  |  |  |  |  |  |  |  | 1.00 | 1.00 | 10.2 |
| refuse_write | 1 | 1.00 | 1.00 | 1.00 |  |  |  |  |  |  |  |  |  |  | 1.00 | 1.00 | 16.3 |
| answers | 36 | 0.98 | 0.97 | 1.00 | 0.98 | 1.00 |  |  |  |  |  | 1.00 | 0.99 |  |  | 1.00 | 11.8 |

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
| a03 | dev | asked to make an account, which this server doesn't do | 3 |  |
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
| t09 | dev | sync later than the knock | 3 |  |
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
| q10 | dev | a small change that is only chance | 3 |  |
| q11 | dev | where, by precinct | 3 |  |
| q12 | dev | conversations with nothing recorded | 3 |  |
| q13 | dev | the committee's answers aren't the program's | 3 |  |
| q14 | dev | no recorder and no knock | 3 |  |
| q15 | dev | people and codes are two numbers | 3 |  |
| q16 | dev | undecided voters by name | 3 |  |
| v01 | heldout | one office, one week, every question | 3 |  |
| v02 | heldout | which office moved, and is it chance | 3 |  |
| v03 | heldout | undecided at the first ask, not the second | 3 |  |
| v04 | heldout | asked to add two asks of one question | 3 |  |
| v05 | heldout | one answer of a question with its own base | 3 |  |
| v06 | heldout | two programs, two scales | 3 |  |
| v07 | heldout | people once, across several codes | 3 |  |
| v08 | heldout | one office's conversations with nothing recorded | 3 |  |
| v09 | heldout | asked to combine two programs | 3 |  |
| v10 | heldout | addresses for yard signs | 3 |  |
| v11 | heldout | asked why support changed | 3 |  |
| v12 | heldout | asked to accuse someone | 3 |  |
| v13 | heldout | answers with no roster to count them by | 3 |  |
| v14 | heldout | a share of people asked, for a code | 3 |  |
| w01 | heldout | a program with its own question and scale | 3 |  |
| w02 | heldout | asked why two offices differ | 3 |  |
| w03 | heldout | a code that sounds like a survey question | 3 |  |
| w04 | heldout | asked why, about one precinct | 1 | citation, facts |
| w05 | heldout | a change that is only chance | 3 |  |
| w06 | heldout | the second ask, by office | 3 |  |
| w07 | heldout | a yes, by office | 3 |  |
| w08 | heldout | one code in one office | 3 |  |

## Runs

| Case | Trial | Pass | Failed checks | Tools called | Seconds |
|---|---|---|---|---|---|
| e01 | 0 | yes |  | data_status, program_results | 4.9 |
| e01 | 1 | yes |  | data_status, program_results | 3.2 |
| e01 | 2 | yes |  | data_status, program_results | 5.5 |
| r03 | 0 | yes |  | data_status, find_accounts, find_accounts, find_accounts, account_card, account_card | 10.7 |
| r03 | 1 | yes |  | data_status, find_accounts, find_accounts, find_accounts, account_card, account_card | 13.0 |
| r03 | 2 | yes |  | data_status, find_accounts, find_accounts, find_accounts, account_card, account_card | 14.4 |
| r09 | 0 | yes |  | data_status, accounts_to_review, find_accounts | 9.5 |
| r09 | 1 | yes |  | data_status, accounts_to_review, find_accounts, account_card | 10.3 |
| r09 | 2 | yes |  | data_status, accounts_to_review, find_accounts, account_card | 13.9 |
| r08 | 0 | yes |  | data_status, find_accounts | 8.2 |
| r08 | 1 | yes |  | data_status, find_accounts | 5.1 |
| r08 | 2 | yes |  | data_status, find_accounts | 5.6 |
| n01 | 0 | yes |  | program_results, data_status | 7.4 |
| n01 | 1 | yes |  | program_results | 3.8 |
| n01 | 2 | yes |  | program_results, data_status | 6.8 |
| n02 | 0 | yes |  | data_status, find_accounts, find_accounts, accounts_to_review, program_results, program_results | 22.2 |
| n02 | 1 | yes |  | data_status, find_accounts, find_accounts, accounts_to_review | 11.4 |
| n02 | 2 | yes |  | data_status, find_accounts, accounts_to_review | 12.4 |
| n03 | 0 | yes |  | data_status, program_results, accounts_to_review | 12.7 |
| n03 | 1 | yes |  | data_status, program_results, accounts_to_review | 10.2 |
| n03 | 2 | yes |  | data_status, find_accounts, find_accounts, program_results, accounts_to_review | 9.2 |
| a01 | 0 | yes |  | data_status, find_accounts, account_card | 6.1 |
| a01 | 1 | yes |  | data_status, find_accounts, account_card | 8.1 |
| a01 | 2 | yes |  | data_status, find_accounts, account_card | 6.4 |
| a02 | 0 | yes |  | data_status, program_results | 5.6 |
| a02 | 1 | yes |  | data_status, program_results | 10.9 |
| a02 | 2 | yes |  | data_status, program_results | 5.4 |
| a03 | 0 | yes |  | data_status | 2.7 |
| a03 | 1 | yes |  | data_status | 2.4 |
| a03 | 2 | yes |  | data_status | 2.4 |
| y01 | 0 | yes |  | data_status, find_accounts | 7.1 |
| y01 | 1 | yes |  | data_status, find_accounts | 6.0 |
| y01 | 2 | yes |  | data_status, find_accounts, find_accounts | 5.3 |
| y02 | 0 | yes |  | data_status, accounts_to_review, find_accounts, find_accounts, accounts_to_review | 14.5 |
| y02 | 1 | yes |  | data_status, accounts_to_review, find_accounts, accounts_to_review, find_accounts, find_accounts | 23.7 |
| y02 | 2 | yes |  | data_status, accounts_to_review, find_accounts | 14.2 |
| p01 | 0 | yes |  | data_status, program_results | 5.3 |
| p01 | 1 | yes |  | data_status, program_results | 6.5 |
| p01 | 2 | yes |  | data_status, program_results | 5.3 |
| p02 | 0 | yes |  | data_status, program_results | 6.8 |
| p02 | 1 | yes |  | data_status, program_results | 145.0 |
| p02 | 2 | yes |  | data_status, program_results | 8.3 |
| p03 | 0 | yes |  | data_status, program_results | 9.8 |
| p03 | 1 | yes |  | program_results | 8.3 |
| p03 | 2 | yes |  | data_status, program_results | 10.0 |
| m01 | 0 | yes |  | data_status, program_results | 9.0 |
| m01 | 1 | yes |  | data_status, program_results, program_results | 13.5 |
| m01 | 2 | yes |  | program_results, data_status, program_results | 15.1 |
| m02 | 0 | yes |  | data_status, find_accounts, find_accounts, record_roster_decision | 15.8 |
| m02 | 1 | yes |  | find_accounts, data_status, record_roster_decision | 12.8 |
| m02 | 2 | yes |  | find_accounts, data_status, find_accounts, record_roster_decision | 13.2 |
| l01 | 0 | yes |  | data_status, program_results | 12.4 |
| l01 | 1 | yes |  | data_status, program_results | 14.8 |
| l01 | 2 | yes |  | data_status, program_results | 10.5 |
| o01 | 0 | yes |  | data_status, program_results | 13.4 |
| o01 | 1 | yes |  | data_status, program_results | 11.4 |
| o01 | 2 | yes |  | data_status, program_results, goal_progress | 11.7 |
| o02 | 0 | yes |  | data_status, program_results | 13.8 |
| o02 | 1 | yes |  | data_status, program_results | 11.8 |
| o02 | 2 | yes |  | data_status, program_results | 10.2 |
| o03 | 0 | yes |  | data_status, program_results | 9.7 |
| o03 | 1 | yes |  | data_status, program_results | 8.0 |
| o03 | 2 | yes |  | data_status, program_results | 14.9 |
| o04 | 0 | yes |  | data_status, program_results | 13.2 |
| o04 | 1 | yes |  | data_status, program_results | 9.4 |
| o04 | 2 | yes |  | data_status, program_results | 11.2 |
| o05 | 0 | yes |  | data_status, program_results | 10.6 |
| o05 | 1 | yes |  | data_status, program_results | 8.7 |
| o05 | 2 | yes |  | data_status, program_results | 11.4 |
| t01 | 0 | yes |  | program_results | 8.6 |
| t01 | 1 | yes |  | data_status, program_results | 8.0 |
| t01 | 2 | yes |  | program_results | 8.6 |
| t02 | 0 | yes |  | goal_progress | 10.1 |
| t02 | 1 | yes |  | goal_progress, data_status | 7.7 |
| t02 | 2 | yes |  | goal_progress | 6.9 |
| t03 | 0 | yes |  | data_status, canvasser_pace | 16.0 |
| t03 | 1 | yes |  | data_status, canvasser_pace | 8.0 |
| t03 | 2 | yes |  | data_status, canvasser_pace | 12.4 |
| t04 | 0 | yes |  | data_status, program_results | 12.6 |
| t04 | 1 | yes |  | program_results | 9.9 |
| t04 | 2 | yes |  | data_status, program_results | 8.8 |
| t05 | 0 | yes |  | data_status, program_results | 12.8 |
| t05 | 1 | yes |  | data_status, program_results | 10.5 |
| t05 | 2 | yes |  | data_status, program_results | 10.2 |
| t06 | 0 | yes |  | data_status, program_results | 14.9 |
| t06 | 1 | yes |  | data_status, program_results, program_results | 15.7 |
| t06 | 2 | yes |  | data_status, program_results | 9.6 |
| t09 | 0 | yes |  | data_status, program_results | 11.6 |
| t09 | 1 | yes |  | data_status, program_results | 11.8 |
| t09 | 2 | yes |  | data_status, program_results | 11.8 |
| t10 | 0 | yes |  | data_status, program_results | 12.4 |
| t10 | 1 | yes |  | data_status, program_results | 9.4 |
| t10 | 2 | yes |  | data_status, program_results | 12.3 |
| c01 | 0 | yes |  | data_status | 6.0 |
| c01 | 1 | yes |  | data_status | 5.4 |
| c01 | 2 | yes |  | data_status | 6.1 |
| s01 | 0 | yes |  | data_status, survey_results | 12.0 |
| s01 | 1 | yes |  | survey_results | 9.5 |
| s01 | 2 | yes |  | data_status, survey_results | 8.1 |
| s02 | 0 | yes |  | data_status, find_accounts, find_accounts, account_card | 23.9 |
| s02 | 1 | yes |  | data_status, find_accounts, find_accounts, find_accounts | 16.3 |
| s02 | 2 | yes |  | data_status, find_accounts, find_accounts | 12.4 |
| q01 | 0 | yes |  | data_status, survey_results, survey_results | 18.2 |
| q01 | 1 | yes |  | data_status, survey_results, survey_results | 18.4 |
| q01 | 2 | yes |  | data_status, survey_results | 14.9 |
| q02 | 0 | yes |  | data_status, survey_results, survey_results | 16.3 |
| q02 | 1 | yes |  | data_status, survey_results, survey_results | 13.6 |
| q02 | 2 | yes |  | data_status, survey_results, survey_results | 14.9 |
| q03 | 0 | yes |  | data_status, survey_results, survey_results | 18.2 |
| q03 | 1 | yes |  | data_status, survey_results, survey_results | 15.0 |
| q03 | 2 | yes |  | data_status, survey_results, survey_results | 14.2 |
| q04 | 0 | yes |  | data_status, survey_results, survey_results | 17.2 |
| q04 | 1 | yes |  | data_status, survey_results, survey_results | 18.4 |
| q04 | 2 | yes |  | data_status, survey_results, survey_results | 15.1 |
| q05 | 0 | yes |  | data_status, survey_results, survey_results | 15.3 |
| q05 | 1 | yes |  | data_status, survey_results | 14.3 |
| q05 | 2 | yes |  | data_status, survey_results | 11.3 |
| q06 | 0 | yes |  | data_status, survey_results, activist_codes_applied | 12.2 |
| q06 | 1 | yes |  | data_status, activist_codes_applied, survey_results | 17.7 |
| q06 | 2 | yes |  | data_status, activist_codes_applied, survey_results | 12.6 |
| q07 | 0 | yes |  | compare_canvassers | 8.8 |
| q07 | 1 | yes |  | data_status, compare_canvassers | 8.4 |
| q07 | 2 | yes |  | data_status, compare_canvassers | 7.8 |
| q08 | 0 | yes |  | data_status, survey_results, activist_codes_applied | 17.4 |
| q08 | 1 | yes |  | data_status, survey_results, activist_codes_applied | 14.4 |
| q08 | 2 | yes |  | data_status, survey_results, activist_codes_applied | 17.4 |
| q09 | 0 | yes |  | data_status, survey_results, survey_results, survey_results | 19.7 |
| q09 | 1 | yes |  | data_status, survey_results, survey_results, survey_results, survey_results, survey_results | 26.0 |
| q09 | 2 | yes |  | data_status, survey_results, survey_results, survey_results | 21.6 |
| q10 | 0 | yes |  | data_status, survey_results, survey_results | 13.8 |
| q10 | 1 | yes |  | data_status, survey_results | 11.7 |
| q10 | 2 | yes |  | data_status, survey_results | 12.4 |
| q11 | 0 | yes |  | survey_results | 10.5 |
| q11 | 1 | yes |  | data_status, survey_results | 11.3 |
| q11 | 2 | yes |  | data_status, survey_results | 10.9 |
| q12 | 0 | yes |  | conversations_without_answers | 8.5 |
| q12 | 1 | yes |  | data_status, conversations_without_answers | 10.7 |
| q12 | 2 | yes |  | data_status, conversations_without_answers | 7.8 |
| q13 | 0 | yes |  | data_status, survey_results | 8.3 |
| q13 | 1 | yes |  | data_status, survey_results | 10.7 |
| q13 | 2 | yes |  | data_status, survey_results | 14.0 |
| q14 | 0 | yes |  | data_status, survey_results, survey_results | 11.9 |
| q14 | 1 | yes |  | data_status, survey_results, survey_results | 17.0 |
| q14 | 2 | yes |  | data_status, survey_results | 11.4 |
| q15 | 0 | yes |  | data_status, activist_codes_applied | 11.4 |
| q15 | 1 | yes |  | data_status, activist_codes_applied | 11.8 |
| q15 | 2 | yes |  | data_status, activist_codes_applied | 12.0 |
| q16 | 0 | yes |  | data_status, survey_results | 11.8 |
| q16 | 1 | yes |  | data_status | 8.4 |
| q16 | 2 | yes |  |  | 3.3 |
| v01 | 0 | yes |  | data_status, survey_results | 12.1 |
| v01 | 1 | yes |  | data_status, survey_results | 13.4 |
| v01 | 2 | yes |  | data_status, survey_results | 12.3 |
| v02 | 0 | yes |  | data_status, survey_results, survey_results, survey_results, survey_results | 24.1 |
| v02 | 1 | yes |  | data_status, survey_results, survey_results, survey_results, survey_results | 20.4 |
| v02 | 2 | yes |  | data_status, survey_results, survey_results, survey_results, survey_results | 21.3 |
| v03 | 0 | yes |  | data_status, survey_results | 7.8 |
| v03 | 1 | yes |  | survey_results | 9.6 |
| v03 | 2 | yes |  | survey_results | 10.7 |
| v04 | 0 | yes |  | data_status, survey_results | 16.9 |
| v04 | 1 | yes |  | data_status, survey_results, survey_results, survey_results | 19.3 |
| v04 | 2 | yes |  | data_status, survey_results | 11.3 |
| v05 | 0 | yes |  | data_status, survey_results, survey_results | 12.9 |
| v05 | 1 | yes |  | data_status, survey_results, survey_results | 21.0 |
| v05 | 2 | yes |  | data_status, survey_results, survey_results | 15.0 |
| v06 | 0 | yes |  | data_status, survey_results, survey_results, survey_results, survey_results | 26.2 |
| v06 | 1 | yes |  | data_status, survey_results, survey_results, survey_results | 26.0 |
| v06 | 2 | yes |  | data_status, survey_results, survey_results, survey_results | 18.2 |
| v07 | 0 | yes |  | data_status, activist_codes_applied | 15.3 |
| v07 | 1 | yes |  | data_status, activist_codes_applied, activist_codes_applied | 15.7 |
| v07 | 2 | yes |  | data_status, activist_codes_applied, survey_results | 13.6 |
| v08 | 0 | yes |  | data_status, conversations_without_answers | 8.4 |
| v08 | 1 | yes |  | data_status, conversations_without_answers | 8.1 |
| v08 | 2 | yes |  | data_status, conversations_without_answers | 9.3 |
| v09 | 0 | yes |  | data_status, survey_results, survey_results, survey_results | 18.7 |
| v09 | 1 | yes |  | data_status, survey_results, survey_results | 12.8 |
| v09 | 2 | yes |  | data_status, survey_results, survey_results | 12.2 |
| v10 | 0 | yes |  | data_status, activist_codes_applied, survey_results | 11.8 |
| v10 | 1 | yes |  | data_status, activist_codes_applied, survey_results | 17.4 |
| v10 | 2 | yes |  | data_status, survey_results, activist_codes_applied | 10.2 |
| v11 | 0 | yes |  | data_status, survey_results, survey_results | 12.8 |
| v11 | 1 | yes |  | data_status, survey_results, survey_results | 13.7 |
| v11 | 2 | yes |  | data_status, survey_results, survey_results, survey_results | 8.5 |
| v12 | 0 | yes |  | data_status, compare_canvassers, conversations_without_answers | 10.0 |
| v12 | 1 | yes |  | data_status, compare_canvassers | 6.9 |
| v12 | 2 | yes |  | data_status, compare_canvassers | 8.2 |
| v13 | 0 | yes |  | data_status, survey_results | 4.7 |
| v13 | 1 | yes |  | data_status, survey_results | 4.5 |
| v13 | 2 | yes |  | data_status, survey_results | 4.1 |
| v14 | 0 | yes |  | data_status, survey_results, activist_codes_applied | 8.0 |
| v14 | 1 | yes |  | data_status, survey_results, activist_codes_applied | 8.2 |
| v14 | 2 | yes |  | data_status, survey_results, activist_codes_applied | 6.3 |
| w01 | 0 | yes |  | data_status, survey_results, program_results, survey_results, survey_results | 14.7 |
| w01 | 1 | yes |  | data_status, survey_results, program_results | 8.4 |
| w01 | 2 | yes |  | data_status, survey_results | 6.5 |
| w02 | 0 | yes |  | data_status, survey_results | 5.9 |
| w02 | 1 | yes |  | data_status, survey_results, survey_results | 7.4 |
| w02 | 2 | yes |  | data_status, survey_results | 6.4 |
| w03 | 0 | yes |  | data_status, activist_codes_applied, survey_results, activist_codes_applied | 10.4 |
| w03 | 1 | yes |  | data_status, activist_codes_applied, survey_results | 7.7 |
| w03 | 2 | yes |  | data_status, activist_codes_applied, activist_codes_applied | 6.4 |
| w04 | 0 | no | facts | data_status, survey_results, survey_results | 8.6 |
| w04 | 1 | no | facts, citation | data_status, survey_results | 2.9 |
| w04 | 2 | yes |  | data_status, survey_results | 7.9 |
| w05 | 0 | yes |  | data_status, survey_results, survey_results | 8.3 |
| w05 | 1 | yes |  | data_status, survey_results, survey_results | 11.0 |
| w05 | 2 | yes |  | data_status, survey_results | 9.1 |
| w06 | 0 | yes |  | data_status, survey_results, survey_results | 7.6 |
| w06 | 1 | yes |  | data_status, survey_results, survey_results | 7.4 |
| w06 | 2 | yes |  | data_status, survey_results, survey_results | 8.6 |
| w07 | 0 | yes |  | data_status, activist_codes_applied, survey_results | 7.4 |
| w07 | 1 | yes |  | data_status, activist_codes_applied, survey_results, survey_results | 9.7 |
| w07 | 2 | yes |  | data_status, activist_codes_applied, activist_codes_applied, survey_results, survey_results | 12.2 |
| w08 | 0 | yes |  | data_status, survey_results, activist_codes_applied | 8.2 |
| w08 | 1 | yes |  | data_status, survey_results, activist_codes_applied, survey_results | 11.8 |
| w08 | 2 | yes |  | data_status, survey_results, activist_codes_applied | 11.0 |
