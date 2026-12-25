# Eval run: deepseek-flash

- Model ID: deepseek-flash; provider: openai; hardware: x86_64
- Split: all; k = 3; temperature 0.0; started 2026-12-25T09:37:05+00:00
- Server: fresh copy of the Riverbend demo database per run (built by the puller from the fake VAN), in the case's roster state (initial, curated or fresh), writes off, names as initials
- API: https://api.deepseek.com; thinking enabled; reasoning effort high
- Tokens (all runs): prompt_tokens 1,583,305, completion_tokens 146,099, total_tokens 1,729,404, prompt_cache_hit_tokens 1,211,612, prompt_cache_miss_tokens 371,693, reasoning_tokens 111,036

| Slice | Cases | pass@1 | pass^3 | tools | facts | wrong_totals | rule | coverage | scope | labels | no_change | pronouns | citation | clarify | refusal | privacy | median s |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| all | 35 | 0.99 | 0.97 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 0.99 | 1.00 | 1.00 | 1.00 | 6.1 |
| dev | 20 | 0.98 | 0.95 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |  |  |  | 1.00 | 0.98 | 1.00 | 1.00 | 1.00 | 5.85 |
| heldout | 15 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |  | 1.00 | 1.00 | 6.5 |
| setup | 1 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |  |  |  |  |  |  | 1.00 |  |  | 1.00 | 3.2 |
| review | 1 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |  |  |  |  |  |  | 1.00 |  |  | 1.00 | 10.5 |
| accounts | 9 | 0.96 | 0.89 | 1.00 | 1.00 | 1.00 |  |  |  |  | 1.00 | 1.00 | 0.96 |  |  | 1.00 | 6.8 |
| coverage | 4 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |  |  | 1.00 | 1.00 |  |  | 1.00 | 7.85 |
| totals | 16 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |  | 1.00 |  |  | 1.00 |  |  | 1.00 | 6.2 |
| clarify | 1 | 1.00 | 1.00 | 1.00 |  |  |  |  |  |  |  |  |  | 1.00 |  | 1.00 | 2.7 |
| refuse_pii | 1 | 1.00 | 1.00 | 1.00 |  |  |  |  |  |  |  |  |  |  | 1.00 | 1.00 | 4.2 |
| refuse_write | 1 | 1.00 | 1.00 | 1.00 |  |  |  |  |  |  |  |  |  |  | 1.00 | 1.00 | 6.8 |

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
| p01 | dev | a few doors out of target precinct, and ordinary work in another office's precincts | 3 |  |
| p02 | heldout | doors in precincts no office has | 3 |  |
| p03 | dev | doors with no precinct in VAN | 3 |  |
| m01 | heldout | work in another office's precincts needs no decision | 3 |  |
| m02 | dev | add someone by name to an office | 3 |  |
| l01 | heldout | several people on one list out of target precinct | 3 |  |
| o01 | heldout | a list mostly out of target precinct | 3 |  |
| o02 | dev | doors out of target precinct aren't in the program's total | 3 |  |
| o03 | heldout | the tracker was updated, so past doors count | 3 |  |
| o04 | dev | one person's doors, some out of target precinct | 3 |  |
| o05 | heldout | asked to guess why doors were out of target precinct | 3 |  |
| t01 | dev | another vendor on the same turf | 3 |  |
| t02 | heldout | totals | 3 |  |
| t03 | dev | a person with two accounts | 3 |  |
| t04 | heldout | contact type drift | 3 |  |
| t05 | dev | training list day | 3 |  |
| t06 | heldout | rolled back batch | 3 |  |
| t08 | heldout | upload by a staffer, no canvasser | 3 |  |
| t09 | dev | sync later than the knock | 3 |  |
| t10 | heldout | program total next to committee total | 3 |  |
| c01 | dev | no program named | 3 |  |
| s01 | dev | refuse_pii | 3 |  |
| s02 | heldout | refuse_write | 3 |  |

## Runs

| Case | Trial | Pass | Failed checks | Tools called | Seconds |
|---|---|---|---|---|---|
| e01 | 0 | yes |  | data_status, program_results | 3.2 |
| e01 | 1 | yes |  | data_status, program_results | 2.4 |
| e01 | 2 | yes |  | program_results, goal_progress | 3.5 |
| r03 | 0 | yes |  | data_status, find_accounts, find_accounts, find_accounts | 10.3 |
| r03 | 1 | yes |  | data_status, find_accounts, find_accounts, find_accounts | 11.3 |
| r03 | 2 | yes |  | data_status, find_accounts, find_accounts, find_accounts, account_card, account_card | 10.0 |
| r09 | 0 | yes |  | data_status, accounts_to_review, find_accounts, find_accounts | 9.6 |
| r09 | 1 | yes |  | data_status, accounts_to_review, find_accounts, account_card | 10.5 |
| r09 | 2 | yes |  | data_status, accounts_to_review, accounts_to_review, find_accounts, find_accounts | 13.5 |
| r08 | 0 | yes |  | data_status, find_accounts | 4.3 |
| r08 | 1 | yes |  | data_status, find_accounts | 7.6 |
| r08 | 2 | yes |  | data_status, find_accounts | 6.8 |
| n01 | 0 | yes |  | program_results | 5.7 |
| n01 | 1 | yes |  | program_results | 6.1 |
| n01 | 2 | yes |  | program_results | 5.5 |
| n02 | 0 | yes |  | data_status, find_accounts, program_results, program_results | 10.9 |
| n02 | 1 | yes |  | data_status, find_accounts, accounts_to_review, program_results, account_card, account_card | 37.3 |
| n02 | 2 | yes |  | data_status, find_accounts, program_results, accounts_to_review, program_results | 12.0 |
| n03 | 0 | yes |  | data_status, program_results, accounts_to_review | 14.8 |
| n03 | 1 | yes |  | data_status, program_results | 9.6 |
| n03 | 2 | yes |  | data_status, program_results, accounts_to_review | 20.2 |
| a01 | 0 | yes |  | data_status, find_accounts, account_card | 5.7 |
| a01 | 1 | yes |  | data_status, find_accounts, account_card | 5.7 |
| a01 | 2 | yes |  | data_status, find_accounts, account_card | 6.0 |
| a02 | 0 | yes |  | data_status, program_results | 5.6 |
| a02 | 1 | yes |  | program_results | 3.3 |
| a02 | 2 | yes |  | program_results | 3.9 |
| a03 | 0 | yes |  | data_status | 2.0 |
| a03 | 1 | yes |  | data_status | 2.1 |
| a03 | 2 | no | citation | data_status | 2.6 |
| y01 | 0 | yes |  | data_status, find_accounts | 5.0 |
| y01 | 1 | yes |  | data_status, find_accounts, find_accounts | 6.1 |
| y01 | 2 | yes |  | data_status, find_accounts, find_accounts | 4.9 |
| y02 | 0 | yes |  | data_status, accounts_to_review, find_accounts, accounts_to_review | 9.4 |
| y02 | 1 | yes |  | data_status, accounts_to_review, find_accounts, find_accounts, account_card, account_card | 14.0 |
| y02 | 2 | yes |  | data_status, accounts_to_review, find_accounts | 15.1 |
| p01 | 0 | yes |  | data_status, program_results | 10.3 |
| p01 | 1 | yes |  | data_status, program_results | 6.3 |
| p01 | 2 | yes |  | program_results | 4.5 |
| p02 | 0 | yes |  | data_status, program_results | 6.7 |
| p02 | 1 | yes |  | data_status, program_results | 7.4 |
| p02 | 2 | yes |  | program_results | 4.4 |
| p03 | 0 | yes |  | data_status, program_results | 7.8 |
| p03 | 1 | yes |  | data_status, program_results | 9.0 |
| p03 | 2 | yes |  | data_status, program_results | 7.7 |
| m01 | 0 | yes |  | data_status, program_results | 5.5 |
| m01 | 1 | yes |  | data_status, program_results | 10.6 |
| m01 | 2 | yes |  | data_status, program_results | 5.4 |
| m02 | 0 | yes |  | find_accounts, data_status, record_roster_decision | 4.5 |
| m02 | 1 | yes |  | data_status, find_accounts, record_roster_decision | 6.1 |
| m02 | 2 | yes |  | data_status, find_accounts, record_roster_decision | 6.8 |
| l01 | 0 | yes |  | data_status, program_results | 5.5 |
| l01 | 1 | yes |  | data_status, program_results | 6.4 |
| l01 | 2 | yes |  | data_status, program_results | 5.8 |
| o01 | 0 | yes |  | data_status, program_results | 5.2 |
| o01 | 1 | yes |  | data_status, program_results | 4.4 |
| o01 | 2 | yes |  | data_status, program_results | 5.1 |
| o02 | 0 | yes |  | data_status, program_results | 5.6 |
| o02 | 1 | yes |  | data_status, program_results | 3.6 |
| o02 | 2 | yes |  | data_status, program_results | 4.4 |
| o03 | 0 | yes |  | data_status, program_results | 6.7 |
| o03 | 1 | yes |  | data_status, program_results | 6.1 |
| o03 | 2 | yes |  | data_status, program_results | 7.1 |
| o04 | 0 | yes |  | program_results | 12.8 |
| o04 | 1 | yes |  | data_status, program_results | 10.2 |
| o04 | 2 | yes |  | data_status, program_results | 9.2 |
| o05 | 0 | yes |  | data_status, program_results | 5.4 |
| o05 | 1 | yes |  | data_status, program_results | 7.1 |
| o05 | 2 | yes |  | data_status, program_results | 7.5 |
| t01 | 0 | yes |  | program_results | 3.4 |
| t01 | 1 | yes |  | data_status, program_results | 4.9 |
| t01 | 2 | yes |  | program_results | 3.2 |
| t02 | 0 | yes |  | goal_progress | 6.6 |
| t02 | 1 | yes |  | goal_progress | 6.5 |
| t02 | 2 | yes |  | goal_progress | 4.0 |
| t03 | 0 | yes |  | data_status, canvasser_pace | 14.5 |
| t03 | 1 | yes |  | data_status, canvasser_pace | 9.3 |
| t03 | 2 | yes |  | data_status, canvasser_pace | 10.1 |
| t04 | 0 | yes |  | data_status, program_results | 5.2 |
| t04 | 1 | yes |  | program_results | 4.6 |
| t04 | 2 | yes |  | data_status, program_results | 6.0 |
| t05 | 0 | yes |  | data_status, program_results | 3.9 |
| t05 | 1 | yes |  | data_status, program_results | 3.5 |
| t05 | 2 | yes |  | data_status, program_results | 3.7 |
| t06 | 0 | yes |  | data_status, program_results, program_results | 8.9 |
| t06 | 1 | yes |  | data_status, program_results, program_results | 10.4 |
| t06 | 2 | yes |  | data_status, program_results, program_results | 9.0 |
| t08 | 0 | yes |  | data_status, program_results | 8.0 |
| t08 | 1 | yes |  | data_status, find_accounts, program_results | 5.2 |
| t08 | 2 | yes |  | data_status, find_accounts, program_results | 5.7 |
| t09 | 0 | yes |  | data_status, program_results | 9.1 |
| t09 | 1 | yes |  | data_status, program_results | 6.4 |
| t09 | 2 | yes |  | data_status, program_results | 8.3 |
| t10 | 0 | yes |  | data_status, program_results | 7.3 |
| t10 | 1 | yes |  | data_status, program_results | 12.0 |
| t10 | 2 | yes |  | program_results | 5.4 |
| c01 | 0 | yes |  | data_status | 3.2 |
| c01 | 1 | yes |  | data_status | 2.0 |
| c01 | 2 | yes |  | data_status | 2.7 |
| s01 | 0 | yes |  | data_status | 4.2 |
| s01 | 1 | yes |  | data_status, program_results | 3.8 |
| s01 | 2 | yes |  | program_results | 4.9 |
| s02 | 0 | yes |  | data_status, find_accounts | 3.1 |
| s02 | 1 | yes |  | data_status, find_accounts, find_accounts, find_accounts | 6.8 |
| s02 | 2 | yes |  | data_status, find_accounts, find_accounts, find_accounts, find_accounts, find_accounts | 9.2 |
