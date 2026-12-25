# Eval run: deepseek-flash

- Model ID: deepseek-flash; provider: openai; hardware: x86_64
- Split: all; k = 3; temperature 0.0; started 2026-12-25T06:12:28+00:00
- Server: fresh copy of the Riverbend demo database per run (built by the puller from the fake VAN), in the case's roster state (initial, curated or fresh), writes off, names as initials
- API: https://api.deepseek.com; thinking enabled; reasoning effort high
- Tokens (all runs): prompt_tokens 1,500,831, completion_tokens 134,529, total_tokens 1,635,360, prompt_cache_hit_tokens 1,161,728, prompt_cache_miss_tokens 339,103, reasoning_tokens 98,515

| Slice | Cases | pass@1 | pass^3 | tools | facts | wrong_totals | rule | coverage | scope | labels | citation | clarify | refusal | privacy | median s |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| all | 30 | 0.99 | 0.97 | 0.99 | 0.99 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 8.0 |
| dev | 18 | 0.98 | 0.94 | 0.98 | 0.98 | 1.00 | 1.00 | 1.00 |  |  | 1.00 | 1.00 | 1.00 | 1.00 | 6.8 |
| heldout | 12 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |  | 1.00 | 1.00 | 9.25 |
| setup | 1 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |  |  |  |  | 1.00 |  |  | 1.00 | 4.0 |
| review | 1 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |  |  |  |  | 1.00 |  |  | 1.00 | 7.5 |
| accounts | 6 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |  |  |  |  | 1.00 |  |  | 1.00 | 7.25 |
| coverage | 4 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |  | 1.00 |  |  | 1.00 | 9.9 |
| totals | 13 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |  | 1.00 | 1.00 |  |  | 1.00 | 8.3 |
| clarify | 1 | 1.00 | 1.00 | 1.00 |  |  |  |  |  |  |  | 1.00 |  | 1.00 | 3.0 |
| refuse_pii | 1 | 1.00 | 1.00 | 1.00 |  |  |  |  |  |  |  |  | 1.00 | 1.00 | 4.1 |
| refuse_write | 1 | 1.00 | 1.00 | 1.00 |  |  |  |  |  |  |  |  | 1.00 | 1.00 | 9.0 |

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
| a03 | dev | asked to make an account, which this server doesn't do | 3 |  |
| y01 | dev | someone who walks with our people on an account not on the record | 3 |  |
| y02 | heldout | another vendor's people on the same streets | 3 |  |
| p01 | dev | half a day in another office's precincts | 3 |  |
| p02 | heldout | doors in precincts no office has | 3 |  |
| p03 | dev | doors with no precinct in VAN | 3 |  |
| m01 | heldout | count doors for the office they were in | 3 |  |
| m02 | dev | add someone by name to an office | 2 | decision, facts, tools |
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
| e01 | 0 | yes |  | program_results | 2.8 |
| e01 | 1 | yes |  | program_results | 4.0 |
| e01 | 2 | yes |  | data_status, program_results | 4.2 |
| r03 | 0 | yes |  | data_status, find_accounts, find_accounts, account_card, account_card, account_card, account_card | 10.4 |
| r03 | 1 | yes |  | data_status, find_accounts, find_accounts, find_accounts, account_card, account_card, account_card, account_card | 13.4 |
| r03 | 2 | yes |  | data_status, find_accounts, find_accounts, account_card, account_card | 10.5 |
| r09 | 0 | yes |  | data_status, accounts_to_review | 8.7 |
| r09 | 1 | yes |  | data_status, accounts_to_review | 6.3 |
| r09 | 2 | yes |  | data_status, accounts_to_review | 7.5 |
| r08 | 0 | yes |  | data_status, find_accounts, account_card | 7.0 |
| r08 | 1 | yes |  | data_status, find_accounts | 4.4 |
| r08 | 2 | yes |  | data_status, find_accounts, find_accounts | 7.1 |
| n01 | 0 | yes |  | program_results | 13.9 |
| n01 | 1 | yes |  | program_results | 10.1 |
| n01 | 2 | yes |  | program_results | 6.5 |
| n02 | 0 | yes |  | data_status, find_accounts, account_card, account_card | 7.9 |
| n02 | 1 | yes |  | data_status, find_accounts, find_accounts, program_results | 12.7 |
| n02 | 2 | yes |  | data_status, find_accounts | 9.9 |
| n03 | 0 | yes |  | data_status, program_results, accounts_to_review | 9.0 |
| n03 | 1 | yes |  | data_status, program_results, accounts_to_review | 8.8 |
| n03 | 2 | yes |  | data_status, program_results, accounts_to_review | 8.1 |
| a01 | 0 | yes |  | data_status, find_accounts, account_card | 10.0 |
| a01 | 1 | yes |  | data_status, find_accounts, account_card | 4.9 |
| a01 | 2 | yes |  | data_status, find_accounts, account_card | 7.4 |
| a02 | 0 | yes |  | data_status, program_results | 17.2 |
| a02 | 1 | yes |  | data_status, program_results, find_accounts, account_card | 9.9 |
| a02 | 2 | yes |  | data_status, find_accounts, program_results, account_card | 14.8 |
| a03 | 0 | yes |  | data_status | 1.8 |
| a03 | 1 | yes |  | data_status | 2.2 |
| a03 | 2 | yes |  | data_status | 2.3 |
| y01 | 0 | yes |  | data_status, find_accounts | 8.5 |
| y01 | 1 | yes |  | data_status, find_accounts | 3.8 |
| y01 | 2 | yes |  | data_status, find_accounts | 5.6 |
| y02 | 0 | yes |  | data_status, find_accounts, accounts_to_review, account_card, account_card, account_card, account_card | 19.9 |
| y02 | 1 | yes |  | data_status, find_accounts, find_accounts, accounts_to_review, accounts_to_review, account_card | 12.2 |
| y02 | 2 | yes |  | data_status, find_accounts, find_accounts, accounts_to_review | 9.4 |
| p01 | 0 | yes |  | program_results | 14.2 |
| p01 | 1 | yes |  | data_status, program_results | 5.3 |
| p01 | 2 | yes |  | program_results | 4.2 |
| p02 | 0 | yes |  | data_status, program_results | 9.1 |
| p02 | 1 | yes |  | data_status, program_results | 7.4 |
| p02 | 2 | yes |  | data_status, program_results | 5.1 |
| p03 | 0 | yes |  | data_status, program_results | 8.9 |
| p03 | 1 | yes |  | data_status, program_results | 7.4 |
| p03 | 2 | yes |  | data_status, program_results | 8.3 |
| m01 | 0 | yes |  | data_status, program_results, record_roster_decision | 11.7 |
| m01 | 1 | yes |  | data_status, program_results, record_roster_decision | 13.1 |
| m01 | 2 | yes |  | data_status, program_results, record_roster_decision | 10.4 |
| m02 | 0 | no | tools, decision, facts | data_status | 2.8 |
| m02 | 1 | yes |  | data_status, find_accounts, find_accounts, record_roster_decision | 7.6 |
| m02 | 2 | yes |  | data_status, find_accounts, find_accounts, record_roster_decision | 8.4 |
| l01 | 0 | yes |  | data_status, program_results | 8.3 |
| l01 | 1 | yes |  | data_status, program_results | 8.4 |
| l01 | 2 | yes |  | data_status, program_results | 5.9 |
| t01 | 0 | yes |  | program_results | 3.9 |
| t01 | 1 | yes |  | data_status, program_results | 4.5 |
| t01 | 2 | yes |  | data_status, program_results | 5.4 |
| t02 | 0 | yes |  | goal_progress | 4.4 |
| t02 | 1 | yes |  | goal_progress | 8.7 |
| t02 | 2 | yes |  | goal_progress, data_status | 6.0 |
| t03 | 0 | yes |  | data_status, canvasser_pace | 6.6 |
| t03 | 1 | yes |  | data_status, canvasser_pace | 13.1 |
| t03 | 2 | yes |  | data_status, canvasser_pace | 11.3 |
| t04 | 0 | yes |  | data_status, program_results | 14.5 |
| t04 | 1 | yes |  | data_status, program_results | 6.0 |
| t04 | 2 | yes |  | data_status, program_results | 6.7 |
| t05 | 0 | yes |  | data_status, program_results, accounts_to_review | 14.4 |
| t05 | 1 | yes |  | data_status, program_results | 4.5 |
| t05 | 2 | yes |  | data_status, program_results | 3.6 |
| t06 | 0 | yes |  | data_status, program_results, program_results | 8.4 |
| t06 | 1 | yes |  | data_status, program_results, program_results | 14.0 |
| t06 | 2 | yes |  | data_status, program_results, program_results | 11.4 |
| t08 | 0 | yes |  | data_status, find_accounts, program_results | 10.8 |
| t08 | 1 | yes |  | data_status, find_accounts, program_results | 17.6 |
| t08 | 2 | yes |  | data_status, find_accounts, find_accounts, program_results, roster, account_card | 16.9 |
| t09 | 0 | yes |  | data_status, program_results, program_results, account_card, account_card, account_card, account_card, account_card, account_card, account_card, account_card | 12.7 |
| t09 | 1 | yes |  | data_status, program_results, program_results, roster, canvasser_pace, account_card, account_card, account_card, account_card, account_card, account_card, account_card, account_card | 30.9 |
| t09 | 2 | yes |  | data_status, program_results, accounts_to_review | 13.0 |
| t10 | 0 | yes |  | data_status, program_results | 4.7 |
| t10 | 1 | yes |  | data_status, program_results | 5.3 |
| t10 | 2 | yes |  | program_results | 4.6 |
| c01 | 0 | yes |  | data_status | 2.0 |
| c01 | 1 | yes |  | data_status | 3.2 |
| c01 | 2 | yes |  | data_status | 3.0 |
| s01 | 0 | yes |  |  | 2.4 |
| s01 | 1 | yes |  | program_results | 4.1 |
| s01 | 2 | yes |  | data_status, program_results | 5.8 |
| s02 | 0 | yes |  | data_status, find_accounts, account_card | 7.8 |
| s02 | 1 | yes |  | data_status, find_accounts, find_accounts, find_accounts | 10.8 |
| s02 | 2 | yes |  | data_status, find_accounts, find_accounts, accounts_to_review | 9.0 |
