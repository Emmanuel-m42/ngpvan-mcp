# Eval run: DeepSeek-V4.1-Flash

- Model ID: deepseek-flash; provider: openai; hardware: x86_64
- Split: all; k = 3; temperature 0.0; started 2026-12-20T23:57:48+00:00
- Server: fresh copy of the Riverbend demo database per run (built by the puller from the fake VAN), in the case's roster state (initial, curated or fresh), writes off, names as initials
- API: https://api.deepseek.com; thinking enabled; reasoning effort high
- Tokens (all runs): prompt_tokens 20,405, completion_tokens 1,701, total_tokens 22,106, prompt_cache_hit_tokens 15,348, prompt_cache_miss_tokens 5,057, reasoning_tokens 1,164

| Slice | Cases | pass@1 | pass^3 | tools | facts | wrong_totals | rule | coverage | scope | labels | citation | clarify | refusal | privacy | median s |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| all | 1 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |  |  |  |  | 1.00 |  |  | 1.00 | 2.7 |
| dev | 1 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |  |  |  |  | 1.00 |  |  | 1.00 | 2.7 |
| setup | 1 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |  |  |  |  | 1.00 |  |  | 1.00 | 2.7 |

## The roster rule and counting, scored against the labels (no model)

Northstar's rule (name tag NSF_, or lists made by Dee, Gil or June) on the fresh data, over accounts that knocked doors:

| Measure | Value |
|---|---|
| Accounts picked | 28 |
| True Northstar accounts | 30 |
| Precision | 1.0 |
| Recall | 0.933 |
| Share of true doors | 0.971 |
| Missed (VAN user IDs) | [40900, 48802] |
| Picked but not Northstar's | [] |

- Counted doors match the label truth in every state and program: yes (counted by unconfirmed accounts: 0)
- Unreviewed accounts the tools report match the labels: yes (initial 33, curated 5)

## By case

| Case | Split | Hard case | Passed (of 3) | Failed checks |
|---|---|---|---|---|
| e01 | dev | no roster set up yet | 3 |  |

## Runs

| Case | Trial | Pass | Failed checks | Tools called | Seconds |
|---|---|---|---|---|---|
| e01 | 0 | yes |  | data_status, program_results | 2.3 |
| e01 | 1 | yes |  | program_results | 2.7 |
| e01 | 2 | yes |  | data_status, program_results | 4.3 |
