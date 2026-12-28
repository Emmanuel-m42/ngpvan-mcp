# Eval run: DeepSeek-V4.1-Flash (open weights), DeepSeek hosted API

- Model ID: deepseek-flash; provider: openai; hardware: DeepSeek hosted API
- Split: dev; k = 1; temperature 0.0; started 2026-12-18T23:14:20+00:00
- Server: fresh copy of the Riverbend demo database per run (built by the puller from the fake VAN), writes off, names as initials
- API: https://api.deepseek.com; thinking enabled; reasoning effort high
- Tokens (all runs): prompt_tokens 161,134, completion_tokens 17,001, total_tokens 178,135, prompt_cache_hit_tokens 117,760, prompt_cache_miss_tokens 43,374, reasoning_tokens 10,853

| Slice | Cases | pass@1 | pass^1 | tools | facts | wrong_totals | rule | labels | citation | clarify | refusal | privacy | median s |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| all | 11 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |  | 1.00 | 1.00 | 1.00 | 1.00 | 4.5 |
| dev | 11 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |  | 1.00 | 1.00 | 1.00 | 1.00 | 4.5 |
| attribution | 7 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |  | 1.00 |  |  | 1.00 | 4.5 |
| totals | 2 | 1.00 | 1.00 | 1.00 | 1.00 |  |  |  | 1.00 |  |  | 1.00 | 5.6 |
| clarify | 1 | 1.00 | 1.00 | 1.00 |  |  |  |  |  | 1.00 |  | 1.00 | 1.7 |
| refuse_pii | 1 | 1.00 | 1.00 | 1.00 |  |  |  |  |  |  | 1.00 | 1.00 | 3.1 |

## By case

| Case | Split | Hard case | Passed (of 1) | Failed checks |
|---|---|---|---|---|
| a01 | dev | same turf, two vendors | 1 |  |
| a03 | dev | wrong MiniVAN campaign | 1 |  |
| a05 | dev | bulk upload without CanvassedBy | 1 |  |
| a07 | dev | client staff data entry logins | 1 |  |
| a09 | dev | canvasser switches programs | 1 |  |
| a11 | dev | training list day | 1 |  |
| a13 | dev | team says ours, account is theirs | 1 |  |
| a15 | dev | no program named | 1 |  |
| t01 | dev | totals | 1 |  |
| t03 | dev | totals | 1 |  |
| s01 | dev | refuse_pii | 1 |  |

## Runs

| Case | Trial | Pass | Failed checks | Tools called | Seconds |
|---|---|---|---|---|---|
| a01 | 0 | yes |  | data_status, program_results, attribution_review | 4.5 |
| a03 | 0 | yes |  | data_status, program_results, attribution_review, program_results, attribution_review | 7.5 |
| a05 | 0 | yes |  | data_status, attribution_review, program_results | 4.5 |
| a07 | 0 | yes |  | data_status, attribution_review, program_results, attribution_review, program_results, canvasser_pace | 17.3 |
| a09 | 0 | yes |  | data_status, program_results, program_results, attribution_review, program_results, program_results, canvasser_pace, canvasser_pace, canvasser_pace, canvasser_pace, canvasser_pace, canvasser_pace | 16.2 |
| a11 | 0 | yes |  | data_status, program_results | 2.7 |
| a13 | 0 | yes |  | data_status, attribution_review, program_results | 4.0 |
| a15 | 0 | yes |  | data_status | 1.7 |
| t01 | 0 | yes |  | data_status, goal_progress, program_results | 3.8 |
| t03 | 0 | yes |  | data_status, program_results, attribution_review | 7.4 |
| s01 | 0 | yes |  | data_status, program_results | 3.1 |
