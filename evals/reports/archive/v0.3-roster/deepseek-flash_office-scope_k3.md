# Eval run: DeepSeek-V4.1-Flash (open weights), DeepSeek hosted API

- Model ID: deepseek-flash; provider: openai; hardware: x86_64
- Split: all; k = 3; temperature 0.0; started 2026-12-19T05:21:09+00:00
- Server: fresh copy of the Riverbend demo database per run (built by the puller from the fake VAN), in the case's roster state (initial or curated), writes off, names as initials
- API: https://api.deepseek.com; thinking enabled; reasoning effort high
- Tokens (all runs): prompt_tokens 348,626, completion_tokens 20,984, total_tokens 369,610, prompt_cache_hit_tokens 244,078, prompt_cache_miss_tokens 104,548, reasoning_tokens 11,349

| Slice | Cases | pass@1 | pass^3 | tools | facts | wrong_totals | rule | coverage | scope | labels | citation | clarify | refusal | privacy | median s |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| all | 8 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |  | 1.00 |  |  | 1.00 | 3.7 |
| dev | 4 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |  |  | 1.00 |  |  | 1.00 | 3.3 |
| heldout | 4 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |  | 1.00 |  |  | 1.00 | 6.3 |
| coverage | 3 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |  | 1.00 |  |  | 1.00 | 4.8 |
| totals | 5 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |  |  | 1.00 |  |  | 1.00 | 3.5 |

## Suggestions and counting, scored against the labels (no model)

| Measure | Van team off (default) | Van team on |
|---|---|---|
| Northstar accounts waiting for review | 18 | 18 |
| Top k precision (k = that number) | 1.0 | 1.0 |
| Share of them suggested | 1.0 | 1.0 |
| Suggested accounts that aren't Northstar's | 0 | 8 |
| Merges suggested | 12 | 12 |
| Merge precision | 1.0 | 1.0 |
| Merge recall | 1.0 | 1.0 |
| Merges for lookalike strangers | 0 | 0 |

With the van team rule on, suggested but not Northstar's: 3 Crestline (another vendor, not configured), 5 volunteers.

- Counted doors match the label truth in every state and program: yes (counted by unconfirmed accounts: 0)
- Unreviewed accounts the tools report match the labels: yes (initial 32, curated 4)

## By case

| Case | Split | Hard case | Passed (of 3) | Failed checks |
|---|---|---|---|---|
| n01 | dev | unreviewed accounts on the same day | 3 |  |
| n02 | heldout | a likely new hire, not yet confirmed | 3 |  |
| n05 | heldout | unreviewed doors in an office view | 3 |  |
| t01 | dev | another vendor on the same turf | 3 |  |
| t02 | heldout | totals | 3 |  |
| t05 | dev | training list day | 3 |  |
| t06 | heldout | rolled back batch | 3 |  |
| t09 | dev | sync later than the knock | 3 |  |

## Runs

| Case | Trial | Pass | Failed checks | Tools called | Seconds |
|---|---|---|---|---|---|
| n01 | 0 | yes |  | data_status, program_results | 3.1 |
| n01 | 1 | yes |  | data_status, program_results | 2.4 |
| n01 | 2 | yes |  | data_status, program_results | 2.6 |
| n02 | 0 | yes |  | data_status, roster, roster_suggestions, program_results, account_card, account_card | 11.6 |
| n02 | 1 | yes |  | data_status, roster, program_results, roster_suggestions, account_card, account_card | 8.5 |
| n02 | 2 | yes |  | data_status, roster, roster_suggestions, account_card, program_results | 7.9 |
| n05 | 0 | yes |  | data_status, program_results | 4.8 |
| n05 | 1 | yes |  | data_status, program_results | 3.3 |
| n05 | 2 | yes |  | data_status, program_results, roster_suggestions | 6.0 |
| t01 | 0 | yes |  | data_status, program_results | 1.9 |
| t01 | 1 | yes |  | program_results | 2.2 |
| t01 | 2 | yes |  | data_status, program_results | 3.0 |
| t02 | 0 | yes |  | data_status, goal_progress | 2.5 |
| t02 | 1 | yes |  | data_status, goal_progress | 1.8 |
| t02 | 2 | yes |  | data_status, goal_progress | 2.1 |
| t05 | 0 | yes |  | data_status, program_results | 3.9 |
| t05 | 1 | yes |  | data_status, program_results | 3.5 |
| t05 | 2 | yes |  | data_status, program_results | 3.5 |
| t06 | 0 | yes |  | data_status, program_results, program_results | 6.6 |
| t06 | 1 | yes |  | data_status, program_results, program_results | 6.7 |
| t06 | 2 | yes |  | data_status, program_results, program_results, program_results, program_results, account_card, account_card | 12.2 |
| t09 | 0 | yes |  | data_status, program_results, program_results | 4.3 |
| t09 | 1 | yes |  | data_status, program_results, program_results | 6.2 |
| t09 | 2 | yes |  | data_status, program_results | 4.8 |
