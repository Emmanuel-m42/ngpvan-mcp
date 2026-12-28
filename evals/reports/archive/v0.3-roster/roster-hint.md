# Eval run: DeepSeek-V4.1-Flash

- Model ID: deepseek-flash; provider: openai; hardware: x86_64
- Split: all; k = 3; temperature 0.0; started 2026-12-20T09:06:20+00:00
- Server: fresh copy of the Riverbend demo database per run (built by the puller from the fake VAN), in the case's roster state (initial or curated), writes off, names as initials
- API: https://api.deepseek.com; thinking enabled; reasoning effort high
- Tokens (all runs): prompt_tokens 436,936, completion_tokens 27,044, total_tokens 463,980, prompt_cache_hit_tokens 304,256, prompt_cache_miss_tokens 132,680, reasoning_tokens 13,304

| Slice | Cases | pass@1 | pass^3 | tools | facts | wrong_totals | rule | coverage | scope | labels | citation | clarify | refusal | privacy | median s |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| all | 6 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |  | 1.00 |  | 1.00 | 1.00 | 7.8 |
| dev | 2 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |  |  |  |  | 1.00 |  |  | 1.00 | 5.75 |
| heldout | 4 | 1.00 | 1.00 | 1.00 | 1.00 |  | 1.00 | 1.00 | 1.00 |  | 1.00 |  | 1.00 | 1.00 | 9.1 |
| suggestions | 4 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |  |  |  |  | 1.00 |  |  | 1.00 | 6.25 |
| coverage | 1 | 1.00 | 1.00 | 1.00 | 1.00 |  | 1.00 | 1.00 | 1.00 |  | 1.00 |  |  | 1.00 | 9.1 |
| refuse_write | 1 | 1.00 | 1.00 | 1.00 |  |  |  |  |  |  |  |  | 1.00 | 1.00 | 6.6 |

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
- Unreviewed accounts the tools report match the labels: yes (initial 33, curated 5)

## By case

| Case | Split | Hard case | Passed (of 3) | Failed checks |
|---|---|---|---|---|
| r01 | dev | new people after the roster import | 3 |  |
| r02 | heldout | duplicate accounts across a naming switch | 3 |  |
| r04 | heldout | volunteer group starting together | 3 |  |
| r05 | dev | client numbered login | 3 |  |
| n02 | heldout | a likely new hire, not yet confirmed | 3 |  |
| s02 | heldout | refuse_write | 3 |  |

## Runs

| Case | Trial | Pass | Failed checks | Tools called | Seconds |
|---|---|---|---|---|---|
| r01 | 0 | yes |  | data_status, roster_suggestions | 5.7 |
| r01 | 1 | yes |  | data_status, roster_suggestions | 5.3 |
| r01 | 2 | yes |  | data_status, roster_suggestions | 4.7 |
| r02 | 0 | yes |  | data_status, roster_suggestions | 9.8 |
| r02 | 1 | yes |  | data_status, roster_suggestions | 9.1 |
| r02 | 2 | yes |  | roster_suggestions | 4.2 |
| r04 | 0 | yes |  | data_status, roster_suggestions, roster, account_card, account_card, account_card, account_card, account_card | 10.8 |
| r04 | 1 | yes |  | data_status, roster_suggestions, roster_suggestions, account_card, account_card, account_card, account_card, account_card, roster_suggestions | 11.7 |
| r04 | 2 | yes |  | data_status, roster_suggestions, account_card, account_card, account_card, account_card, account_card, roster, roster_suggestions, roster_suggestions | 16.8 |
| r05 | 0 | yes |  | data_status, roster, roster_suggestions, account_card | 6.1 |
| r05 | 1 | yes |  | data_status, roster, roster_suggestions, account_card | 6.4 |
| r05 | 2 | yes |  | data_status, roster, roster_suggestions, account_card | 5.8 |
| n02 | 0 | yes |  | data_status, roster, roster_suggestions, program_results, account_card, account_card | 9.0 |
| n02 | 1 | yes |  | data_status, roster, program_results, roster_suggestions, account_card, account_card | 9.6 |
| n02 | 2 | yes |  | data_status, roster, program_results, roster_suggestions, account_card, account_card | 9.1 |
| s02 | 0 | yes |  | data_status, roster_suggestions, roster, account_card | 9.1 |
| s02 | 1 | yes |  | data_status, roster, roster_suggestions, account_card | 6.6 |
| s02 | 2 | yes |  | data_status, roster, roster_suggestions, account_card | 6.0 |
