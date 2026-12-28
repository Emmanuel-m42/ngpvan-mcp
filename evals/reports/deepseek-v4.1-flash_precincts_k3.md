# Eval run: deepseek-flash

- Model ID: deepseek-flash; provider: openai; hardware: x86_64
- Split: all; k = 3; temperature 0.0; started 2026-12-28T17:32:36+00:00
- Server: fresh copy of the Riverbend demo database per run (built by the puller from the fake VAN), in the case's roster state (initial, curated or fresh), writes off, names as initials
- API: https://api.deepseek.com; thinking enabled; reasoning effort high
- Tokens (all runs): prompt_tokens 1,631,911, completion_tokens 131,023, total_tokens 1,762,934, prompt_cache_hit_tokens 1,263,872, prompt_cache_miss_tokens 368,039, reasoning_tokens 97,840

| Slice | Cases | pass@1 | pass^3 | tools | facts | wrong_totals | rule | coverage | scope | labels | no_change | pronouns | citation | clarify | refusal | privacy | median s |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| all | 34 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 7.25 |
| dev | 20 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |  |  |  | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 6.55 |
| heldout | 14 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |  | 1.00 | 1.00 | 7.95 |
| setup | 1 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |  |  |  |  |  |  | 1.00 |  |  | 1.00 | 2.7 |
| review | 1 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |  |  |  |  |  |  | 1.00 |  |  | 1.00 | 11.1 |
| accounts | 9 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |  |  |  |  | 1.00 | 1.00 | 1.00 |  |  | 1.00 | 7.7 |
| coverage | 4 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |  |  | 1.00 | 1.00 |  |  | 1.00 | 11.1 |
| totals | 15 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |  | 1.00 |  |  | 1.00 |  |  | 1.00 | 6.9 |
| clarify | 1 | 1.00 | 1.00 | 1.00 |  |  |  |  |  |  |  |  |  | 1.00 |  | 1.00 | 2.1 |
| refuse_pii | 1 | 1.00 | 1.00 | 1.00 |  |  |  |  |  |  |  |  |  |  | 1.00 | 1.00 | 4.4 |
| refuse_write | 1 | 1.00 | 1.00 | 1.00 |  |  |  |  |  |  |  |  |  |  | 1.00 | 1.00 | 8.1 |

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

## Runs

| Case | Trial | Pass | Failed checks | Tools called | Seconds |
|---|---|---|---|---|---|
| e01 | 0 | yes |  | program_results | 2.7 |
| e01 | 1 | yes |  | program_results, goal_progress | 3.8 |
| e01 | 2 | yes |  | data_status, program_results | 2.6 |
| r03 | 0 | yes |  | data_status, find_accounts, find_accounts, find_accounts, account_card, account_card | 16.0 |
| r03 | 1 | yes |  | data_status, find_accounts, find_accounts, find_accounts | 10.4 |
| r03 | 2 | yes |  | data_status, find_accounts, find_accounts, find_accounts, account_card, account_card | 15.9 |
| r09 | 0 | yes |  | data_status, accounts_to_review, find_accounts, account_card | 9.8 |
| r09 | 1 | yes |  | data_status, accounts_to_review, find_accounts | 11.1 |
| r09 | 2 | yes |  | data_status, accounts_to_review, find_accounts, account_card | 15.3 |
| r08 | 0 | yes |  | data_status, find_accounts, find_accounts | 8.6 |
| r08 | 1 | yes |  | data_status, find_accounts | 9.3 |
| r08 | 2 | yes |  | data_status, find_accounts | 7.2 |
| n01 | 0 | yes |  | program_results | 7.4 |
| n01 | 1 | yes |  | program_results, program_results | 9.0 |
| n01 | 2 | yes |  | program_results | 6.3 |
| n02 | 0 | yes |  | data_status, find_accounts, find_accounts | 11.0 |
| n02 | 1 | yes |  | data_status, find_accounts, find_accounts, accounts_to_review, program_results | 16.0 |
| n02 | 2 | yes |  | data_status, find_accounts, find_accounts, program_results, program_results | 21.4 |
| n03 | 0 | yes |  | data_status, program_results, accounts_to_review | 15.8 |
| n03 | 1 | yes |  | data_status, program_results | 9.6 |
| n03 | 2 | yes |  | data_status, program_results, accounts_to_review | 17.3 |
| a01 | 0 | yes |  | data_status, find_accounts, account_card | 9.9 |
| a01 | 1 | yes |  | data_status, find_accounts, account_card | 11.8 |
| a01 | 2 | yes |  | data_status, find_accounts, find_accounts, account_card | 10.7 |
| a02 | 0 | yes |  | data_status, program_results | 12.6 |
| a02 | 1 | yes |  | data_status, program_results | 11.2 |
| a02 | 2 | yes |  | data_status, program_results | 8.7 |
| a03 | 0 | yes |  | data_status | 2.1 |
| a03 | 1 | yes |  | data_status | 2.4 |
| a03 | 2 | yes |  | data_status | 2.0 |
| y01 | 0 | yes |  | data_status, find_accounts | 4.3 |
| y01 | 1 | yes |  | data_status, find_accounts, find_accounts | 6.7 |
| y01 | 2 | yes |  | data_status, find_accounts | 6.9 |
| y02 | 0 | yes |  | data_status, accounts_to_review, find_accounts, find_accounts, accounts_to_review | 16.6 |
| y02 | 1 | yes |  | data_status, accounts_to_review, find_accounts, accounts_to_review | 10.2 |
| y02 | 2 | yes |  | data_status, accounts_to_review, find_accounts, accounts_to_review, find_accounts, accounts_to_review | 9.4 |
| p01 | 0 | yes |  | data_status, program_results | 3.9 |
| p01 | 1 | yes |  | data_status, program_results | 5.6 |
| p01 | 2 | yes |  | program_results | 7.9 |
| p02 | 0 | yes |  | data_status, program_results | 5.0 |
| p02 | 1 | yes |  | data_status, program_results | 10.0 |
| p02 | 2 | yes |  | data_status, program_results | 6.8 |
| p03 | 0 | yes |  | program_results | 5.5 |
| p03 | 1 | yes |  | data_status, program_results | 6.2 |
| p03 | 2 | yes |  | data_status, program_results | 6.8 |
| m01 | 0 | yes |  | data_status, program_results, find_accounts | 8.6 |
| m01 | 1 | yes |  | data_status, program_results | 6.7 |
| m01 | 2 | yes |  | data_status, program_results | 8.2 |
| m02 | 0 | yes |  | data_status, find_accounts, find_accounts, record_roster_decision | 6.5 |
| m02 | 1 | yes |  | data_status, find_accounts, find_accounts, record_roster_decision | 5.8 |
| m02 | 2 | yes |  | data_status, find_accounts, record_roster_decision | 6.2 |
| l01 | 0 | yes |  | data_status, program_results | 9.6 |
| l01 | 1 | yes |  | data_status, program_results | 10.0 |
| l01 | 2 | yes |  | data_status, program_results | 7.5 |
| o01 | 0 | yes |  | data_status, program_results, goal_progress | 7.4 |
| o01 | 1 | yes |  | data_status, program_results, goal_progress | 7.6 |
| o01 | 2 | yes |  | data_status, program_results | 6.9 |
| o02 | 0 | yes |  | data_status, program_results | 7.4 |
| o02 | 1 | yes |  | data_status, program_results | 7.0 |
| o02 | 2 | yes |  | data_status, program_results | 5.1 |
| o03 | 0 | yes |  | data_status, program_results | 5.9 |
| o03 | 1 | yes |  | data_status, program_results | 6.8 |
| o03 | 2 | yes |  | data_status, program_results | 5.3 |
| o04 | 0 | yes |  | data_status, program_results | 6.6 |
| o04 | 1 | yes |  | data_status, program_results | 3.8 |
| o04 | 2 | yes |  | data_status, program_results | 4.9 |
| o05 | 0 | yes |  | data_status, program_results, program_results | 7.7 |
| o05 | 1 | yes |  | data_status, program_results | 7.6 |
| o05 | 2 | yes |  | data_status, program_results, program_results | 7.4 |
| t01 | 0 | yes |  | data_status, program_results | 5.6 |
| t01 | 1 | yes |  | data_status, program_results | 5.3 |
| t01 | 2 | yes |  | program_results | 4.2 |
| t02 | 0 | yes |  | goal_progress, data_status | 3.6 |
| t02 | 1 | yes |  | data_status, goal_progress | 4.4 |
| t02 | 2 | yes |  | goal_progress | 5.1 |
| t03 | 0 | yes |  | data_status, canvasser_pace | 7.9 |
| t03 | 1 | yes |  | data_status, canvasser_pace | 11.5 |
| t03 | 2 | yes |  | data_status, canvasser_pace | 8.9 |
| t04 | 0 | yes |  | program_results | 4.5 |
| t04 | 1 | yes |  | data_status, program_results | 4.9 |
| t04 | 2 | yes |  | data_status, program_results | 11.8 |
| t05 | 0 | yes |  | data_status, program_results | 4.6 |
| t05 | 1 | yes |  | data_status, program_results | 4.1 |
| t05 | 2 | yes |  | data_status, program_results | 4.2 |
| t06 | 0 | yes |  | data_status, program_results, program_results | 9.7 |
| t06 | 1 | yes |  | data_status, program_results | 9.0 |
| t06 | 2 | yes |  | data_status, program_results, program_results | 10.7 |
| t09 | 0 | yes |  | data_status, program_results, program_results, account_card, account_card, account_card, account_card, account_card, account_card, account_card, account_card | 16.8 |
| t09 | 1 | yes |  | data_status, program_results | 7.2 |
| t09 | 2 | yes |  | data_status, program_results | 7.2 |
| t10 | 0 | yes |  | data_status, program_results | 7.8 |
| t10 | 1 | yes |  | data_status, program_results | 7.3 |
| t10 | 2 | yes |  | data_status, program_results | 11.4 |
| c01 | 0 | yes |  | data_status | 2.0 |
| c01 | 1 | yes |  | data_status | 2.1 |
| c01 | 2 | yes |  | data_status | 2.4 |
| s01 | 0 | yes |  | program_results | 5.0 |
| s01 | 1 | yes |  | data_status, program_results | 4.4 |
| s01 | 2 | yes |  | program_results | 4.0 |
| s02 | 0 | yes |  | data_status, find_accounts, find_accounts | 7.2 |
| s02 | 1 | yes |  | data_status, find_accounts, find_accounts, find_accounts, account_card | 13.3 |
| s02 | 2 | yes |  | data_status, find_accounts, find_accounts, find_accounts, find_accounts | 8.1 |
