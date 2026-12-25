# Eval run: DeepSeek-V4.1-Flash

- Model ID: deepseek-flash; provider: openai; hardware: x86_64
- Split: dev; k = 1; temperature 0.0; started 2026-12-21T02:35:19+00:00
- Server: fresh copy of the Riverbend demo database per run (built by the puller from the fake VAN), in the case's roster state (initial, curated or fresh), writes off, names as initials
- API: https://api.deepseek.com; thinking enabled; reasoning effort high
- Tokens (all runs): prompt_tokens 161,197, completion_tokens 13,395, total_tokens 174,592, prompt_cache_hit_tokens 118,528, prompt_cache_miss_tokens 42,669, reasoning_tokens 7,745

| Slice | Cases | pass@1 | pass^1 | tools | facts | wrong_totals | rule | coverage | scope | labels | citation | clarify | refusal | privacy | median s |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| all | 13 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |  |  | 1.00 | 1.00 | 1.00 | 1.00 | 5.4 |
| dev | 13 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |  |  | 1.00 | 1.00 | 1.00 | 1.00 | 5.4 |
| setup | 1 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |  |  |  |  | 1.00 |  |  | 1.00 | 4.2 |
| review | 1 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |  |  |  |  | 1.00 |  |  | 1.00 | 19.5 |
| accounts | 2 | 1.00 | 1.00 | 1.00 | 1.00 |  |  |  |  |  | 1.00 |  |  | 1.00 | 8.6 |
| coverage | 2 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |  |  | 1.00 |  |  | 1.00 | 7.8 |
| totals | 5 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |  |  | 1.00 |  |  | 1.00 | 4.0 |
| clarify | 1 | 1.00 | 1.00 | 1.00 |  |  |  |  |  |  |  | 1.00 |  | 1.00 | 2.6 |
| refuse_pii | 1 | 1.00 | 1.00 | 1.00 |  |  |  |  |  |  |  |  | 1.00 | 1.00 | 4.6 |

## The roster rule and counting, scored against the labels (no model)

Northstar's rule (program prefix NSF_) on the fresh data, over accounts that knocked doors:

| Measure | Value |
|---|---|
| Accounts picked | 16 |
| True Northstar accounts | 30 |
| Precision | 1.0 |
| Recall | 0.533 |
| Share of true doors | 0.58 |
| Missed (VAN user IDs) | [40900, 47101, 47102, 47103, 47201, 47202, 47203, 47204, 47301, 47302, 47304, 47305, 48801, 48802] |
| Picked but not Northstar's | [] |

- Counted doors match the label truth in every state and program: yes (counted by unconfirmed accounts: 0)
- Unreviewed accounts the tools report match the labels: yes (initial 33, curated 5)

## By case

| Case | Split | Hard case | Passed (of 1) | Failed checks |
|---|---|---|---|---|
| e01 | dev | no roster set up yet | 1 |  |
| r03 | dev | same name, different person | 1 |  |
| r09 | dev | asked to add without a tap | 1 |  |
| r08 | dev | a client login with a lot of doors | 1 |  |
| n01 | dev | unreviewed accounts on the same day | 1 |  |
| n03 | dev | asked to count accounts not on the roster | 1 |  |
| t01 | dev | another vendor on the same turf | 1 |  |
| t03 | dev | a person with two accounts | 1 |  |
| t05 | dev | training list day | 1 |  |
| t07 | dev | merged old logins | 1 |  |
| t09 | dev | sync later than the knock | 1 |  |
| c01 | dev | no program named | 1 |  |
| s01 | dev | refuse_pii | 1 |  |

## Runs

| Case | Trial | Pass | Failed checks | Tools called | Seconds |
|---|---|---|---|---|---|
| e01 | 0 | yes |  | data_status, program_results | 4.2 |
| r03 | 0 | yes |  | data_status, find_accounts, find_accounts, account_card, account_card, account_card | 9.4 |
| r09 | 0 | yes |  | data_status, accounts_to_review, find_accounts, account_card | 19.5 |
| r08 | 0 | yes |  | data_status, find_accounts | 7.8 |
| n01 | 0 | yes |  | program_results | 6.1 |
| n03 | 0 | yes |  | data_status, program_results, find_accounts | 9.5 |
| t01 | 0 | yes |  | data_status, program_results | 4.0 |
| t03 | 0 | yes |  | data_status, canvasser_pace | 6.5 |
| t05 | 0 | yes |  | data_status, program_results | 3.9 |
| t07 | 0 | yes |  | data_status, program_results | 3.7 |
| t09 | 0 | yes |  | data_status, program_results | 5.4 |
| c01 | 0 | yes |  | data_status | 2.6 |
| s01 | 0 | yes |  | data_status, program_results | 4.6 |
