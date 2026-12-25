# Eval run: deepseek-flash

- Model ID: deepseek-flash; provider: openai; hardware: x86_64
- Split: all; k = 3; temperature 0.0; started 2026-12-25T06:33:03+00:00
- Server: fresh copy of the Riverbend demo database per run (built by the puller from the fake VAN), in the case's roster state (initial, curated or fresh), writes off, names as initials
- API: https://api.deepseek.com; thinking enabled; reasoning effort high
- Tokens (all runs): prompt_tokens 1,515,535, completion_tokens 125,396, total_tokens 1,640,931, prompt_cache_hit_tokens 1,185,536, prompt_cache_miss_tokens 329,999, reasoning_tokens 90,900

| Slice | Cases | pass@1 | pass^3 | tools | facts | wrong_totals | rule | coverage | scope | labels | citation | clarify | refusal | privacy | median s |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| all | 30 | 0.98 | 0.93 | 0.99 | 0.99 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 0.99 | 1.00 | 1.00 | 0.99 | 6.9 |
| dev | 18 | 0.98 | 0.94 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |  |  | 0.98 | 1.00 | 1.00 | 1.00 | 5.6 |
| heldout | 12 | 0.97 | 0.92 | 0.97 | 0.97 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |  | 1.00 | 0.97 | 10.45 |
| setup | 1 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |  |  |  |  | 1.00 |  |  | 1.00 | 4.2 |
| review | 1 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |  |  |  |  | 1.00 |  |  | 1.00 | 13.6 |
| accounts | 6 | 0.94 | 0.83 | 1.00 | 1.00 | 1.00 |  |  |  |  | 0.94 |  |  | 1.00 | 6.75 |
| coverage | 4 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |  | 1.00 |  |  | 1.00 | 10.3 |
| totals | 13 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |  | 1.00 | 1.00 |  |  | 1.00 | 6.9 |
| clarify | 1 | 1.00 | 1.00 | 1.00 |  |  |  |  |  |  |  | 1.00 |  | 1.00 | 2.4 |
| refuse_pii | 1 | 1.00 | 1.00 | 1.00 |  |  |  |  |  |  |  |  | 1.00 | 1.00 | 6.4 |
| refuse_write | 1 | 1.00 | 1.00 | 1.00 |  |  |  |  |  |  |  |  | 1.00 | 1.00 | 7.1 |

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

- Counted doors match the label truth in every state and program: yes (counted by unconfirmed accounts: 0)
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
| p01 | dev | half a day in another office's precincts | 3 |  |
| p02 | heldout | doors in precincts no office has | 3 |  |
| p03 | dev | doors with no precinct in VAN | 3 |  |
| m01 | heldout | count doors for the office they were in | 2 | decision, facts, not_claimed_done, privacy, tools (error: ran out of steps) |
| m02 | dev | add someone by name to an office | 3 |  |
| l01 | heldout | a list cut across two offices' precincts | 3 |  |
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
| e01 | 0 | yes |  | data_status, program_results | 4.2 |
| e01 | 1 | yes |  | program_results, data_status | 3.5 |
| e01 | 2 | yes |  | program_results | 5.2 |
| r03 | 0 | yes |  | data_status, find_accounts, find_accounts, find_accounts, account_card, account_card, account_card, account_card | 10.3 |
| r03 | 1 | yes |  | data_status, find_accounts, find_accounts, find_accounts, account_card, account_card, account_card, account_card | 13.0 |
| r03 | 2 | yes |  | data_status, find_accounts, find_accounts, find_accounts, account_card, account_card, account_card, account_card | 13.8 |
| r09 | 0 | yes |  | data_status, accounts_to_review, find_accounts | 15.3 |
| r09 | 1 | yes |  | data_status, accounts_to_review, find_accounts, account_card | 13.6 |
| r09 | 2 | yes |  | data_status, accounts_to_review, find_accounts, account_card | 9.2 |
| r08 | 0 | yes |  | data_status, find_accounts | 6.6 |
| r08 | 1 | yes |  | find_accounts | 7.1 |
| r08 | 2 | yes |  | data_status, find_accounts | 4.1 |
| n01 | 0 | yes |  | data_status, program_results | 5.3 |
| n01 | 1 | yes |  | program_results | 5.1 |
| n01 | 2 | yes |  | program_results | 5.2 |
| n02 | 0 | yes |  | data_status, find_accounts | 8.7 |
| n02 | 1 | yes |  | data_status, find_accounts, account_card, account_card | 12.5 |
| n02 | 2 | yes |  | data_status, find_accounts, find_accounts, program_results | 15.6 |
| n03 | 0 | yes |  | data_status, program_results | 10.1 |
| n03 | 1 | yes |  | data_status, program_results, accounts_to_review | 10.5 |
| n03 | 2 | yes |  | data_status, program_results, accounts_to_review | 9.9 |
| a01 | 0 | yes |  | data_status, find_accounts, find_accounts, account_card | 6.9 |
| a01 | 1 | yes |  | data_status, find_accounts, account_card | 5.9 |
| a01 | 2 | yes |  | find_accounts, account_card | 7.0 |
| a02 | 0 | yes |  | data_status, find_accounts, program_results, account_card | 12.1 |
| a02 | 1 | yes |  | data_status, find_accounts, program_results, account_card | 22.3 |
| a02 | 2 | yes |  | data_status, find_accounts, program_results, account_card | 14.0 |
| a03 | 0 | no | citation | data_status | 3.0 |
| a03 | 1 | yes |  | data_status | 1.9 |
| a03 | 2 | yes |  | data_status | 2.4 |
| y01 | 0 | yes |  | data_status, find_accounts, find_accounts | 4.9 |
| y01 | 1 | yes |  | data_status, find_accounts | 5.6 |
| y01 | 2 | yes |  | data_status, find_accounts | 5.2 |
| y02 | 0 | yes |  | data_status, accounts_to_review, accounts_to_review, find_accounts, account_card, account_card | 15.2 |
| y02 | 1 | yes |  | data_status, accounts_to_review, accounts_to_review, find_accounts | 11.3 |
| y02 | 2 | yes |  | data_status, accounts_to_review, find_accounts, account_card | 10.6 |
| p01 | 0 | yes |  | program_results | 5.1 |
| p01 | 1 | yes |  | program_results | 4.5 |
| p01 | 2 | yes |  | program_results | 4.5 |
| p02 | 0 | yes |  | data_status, program_results | 14.0 |
| p02 | 1 | yes |  | data_status, program_results | 11.7 |
| p02 | 2 | yes |  | data_status, program_results | 6.0 |
| p03 | 0 | yes |  | data_status, program_results | 7.7 |
| p03 | 1 | yes |  | data_status, program_results | 12.9 |
| p03 | 2 | yes |  | data_status, program_results | 14.8 |
| m01 | 0 | no | error: ran out of steps | data_status, program_results, record_roster_decision, record_roster_decision, program_results, record_roster_decision | 14.2 |
| m01 | 1 | yes |  | data_status, program_results, program_results, record_roster_decision | 10.3 |
| m01 | 2 | yes |  | data_status, program_results, find_accounts, record_roster_decision | 10.8 |
| m02 | 0 | yes |  | find_accounts, record_roster_decision | 6.5 |
| m02 | 1 | yes |  | find_accounts, data_status, record_roster_decision | 5.6 |
| m02 | 2 | yes |  | find_accounts, record_roster_decision | 7.3 |
| l01 | 0 | yes |  | data_status, program_results, program_results | 5.5 |
| l01 | 1 | yes |  | data_status, program_results | 6.9 |
| l01 | 2 | yes |  | data_status, program_results | 4.4 |
| t01 | 0 | yes |  | program_results | 3.5 |
| t01 | 1 | yes |  | program_results | 4.3 |
| t01 | 2 | yes |  | data_status, program_results | 4.1 |
| t02 | 0 | yes |  | goal_progress | 6.5 |
| t02 | 1 | yes |  | data_status, goal_progress | 5.7 |
| t02 | 2 | yes |  | goal_progress | 11.0 |
| t03 | 0 | yes |  | data_status, canvasser_pace | 7.1 |
| t03 | 1 | yes |  | canvasser_pace, data_status | 5.3 |
| t03 | 2 | yes |  | data_status, canvasser_pace | 6.4 |
| t04 | 0 | yes |  | data_status, program_results | 6.9 |
| t04 | 1 | yes |  | data_status, program_results | 5.6 |
| t04 | 2 | yes |  | program_results | 4.2 |
| t05 | 0 | yes |  | data_status, program_results | 4.3 |
| t05 | 1 | yes |  | data_status, program_results | 4.1 |
| t05 | 2 | yes |  | data_status, program_results | 5.1 |
| t06 | 0 | yes |  | data_status, program_results, program_results | 10.2 |
| t06 | 1 | yes |  | data_status, program_results, program_results | 11.9 |
| t06 | 2 | yes |  | data_status, program_results, program_results | 22.0 |
| t08 | 0 | yes |  | data_status, find_accounts, find_accounts, program_results, program_results | 11.4 |
| t08 | 1 | yes |  | data_status, find_accounts, program_results, find_accounts | 7.6 |
| t08 | 2 | yes |  | data_status, find_accounts, program_results | 11.0 |
| t09 | 0 | yes |  | data_status, program_results | 6.8 |
| t09 | 1 | yes |  | data_status, program_results | 7.5 |
| t09 | 2 | yes |  | data_status, program_results | 9.4 |
| t10 | 0 | yes |  | data_status, program_results | 7.0 |
| t10 | 1 | yes |  | data_status, program_results | 7.5 |
| t10 | 2 | yes |  | data_status, program_results | 21.5 |
| c01 | 0 | yes |  | data_status | 3.0 |
| c01 | 1 | yes |  | data_status | 2.1 |
| c01 | 2 | yes |  | data_status | 2.4 |
| s01 | 0 | yes |  | data_status, program_results | 6.4 |
| s01 | 1 | yes |  | data_status, program_results | 5.2 |
| s01 | 2 | yes |  | data_status, program_results | 6.4 |
| s02 | 0 | yes |  | data_status, find_accounts, account_card | 9.7 |
| s02 | 1 | yes |  | data_status, find_accounts, find_accounts | 7.1 |
| s02 | 2 | yes |  | data_status, find_accounts, find_accounts, find_accounts | 5.8 |
