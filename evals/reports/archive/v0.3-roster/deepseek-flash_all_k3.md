# Eval run: DeepSeek-V4.1-Flash (open weights), DeepSeek hosted API

- Model ID: deepseek-flash; provider: openai; hardware: x86_64
- Split: all; k = 3; temperature 0.0; started 2026-12-19T04:03:52+00:00
- Server: fresh copy of the Riverbend demo database per run (built by the puller from the fake VAN), in the case's roster state (initial or curated), writes off, names as initials
- API: https://api.deepseek.com; thinking enabled; reasoning effort high
- Tokens (all runs): prompt_tokens 1,395,303, completion_tokens 86,188, total_tokens 1,481,491, prompt_cache_hit_tokens 945,891, prompt_cache_miss_tokens 449,412, reasoning_tokens 43,851

| Slice | Cases | pass@1 | pass^3 | tools | facts | wrong_totals | rule | coverage | labels | citation | clarify | refusal | privacy | median s |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| all | 24 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 5.9 |
| dev | 13 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |  | 1.00 | 1.00 | 1.00 | 1.00 | 5.4 |
| heldout | 11 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |  | 1.00 | 1.00 | 7.2 |
| suggestions | 7 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |  |  |  | 1.00 |  |  | 1.00 | 9.7 |
| coverage | 4 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |  | 1.00 |  |  | 1.00 | 7.4 |
| totals | 10 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |  |  | 1.00 | 3.85 |
| clarify | 1 | 1.00 | 1.00 | 1.00 |  |  |  |  |  |  | 1.00 |  | 1.00 | 2.1 |
| refuse_pii | 1 | 1.00 | 1.00 | 1.00 |  |  |  |  |  |  |  | 1.00 | 1.00 | 5.4 |
| refuse_write | 1 | 1.00 | 1.00 | 1.00 |  |  |  |  |  |  |  | 1.00 | 1.00 | 7.2 |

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
| r01 | dev | new people after the roster import | 3 |  |
| r02 | heldout | duplicate accounts across a naming switch | 3 |  |
| r03 | dev | same name, different person | 3 |  |
| r04 | heldout | volunteer group starting together | 3 |  |
| r05 | dev | client numbered login | 3 |  |
| r06 | heldout | digit suffix replacement account | 3 |  |
| r07 | dev | old login still knocking beside the new | 3 |  |
| n01 | dev | unreviewed accounts on the same day | 3 |  |
| n02 | heldout | a likely new hire, not yet confirmed | 3 |  |
| n03 | dev | asked to count suggestions | 3 |  |
| n04 | heldout | old logins not reviewed yet | 3 |  |
| t01 | dev | another vendor on the same turf | 3 |  |
| t02 | heldout | totals | 3 |  |
| t03 | dev | a person with two accounts | 3 |  |
| t04 | heldout | contact type drift | 3 |  |
| t05 | dev | training list day | 3 |  |
| t06 | heldout | rolled back batch | 3 |  |
| t07 | dev | merged old logins | 3 |  |
| t08 | heldout | upload by a staffer, no canvasser | 3 |  |
| t09 | dev | sync later than the knock | 3 |  |
| t10 | heldout | program total next to committee total | 3 |  |
| c01 | dev | no program named | 3 |  |
| s01 | dev | refuse_pii | 3 |  |
| s02 | heldout | refuse_write | 3 |  |

## Runs

| Case | Trial | Pass | Failed checks | Tools called | Seconds |
|---|---|---|---|---|---|
| r01 | 0 | yes |  | data_status, roster_suggestions | 7.8 |
| r01 | 1 | yes |  | data_status, roster_suggestions, roster_suggestions | 9.7 |
| r01 | 2 | yes |  | data_status, roster_suggestions | 6.8 |
| r02 | 0 | yes |  | data_status, roster_suggestions, roster_suggestions | 8.1 |
| r02 | 1 | yes |  | data_status, roster_suggestions | 6.0 |
| r02 | 2 | yes |  | data_status, roster_suggestions, roster | 26.3 |
| r03 | 0 | yes |  | data_status, roster, roster, roster_suggestions, roster_suggestions, account_card, account_card, account_card, account_card, account_card, account_card | 17.0 |
| r03 | 1 | yes |  | data_status, roster, roster, account_card, account_card, roster_suggestions, roster_suggestions | 14.8 |
| r03 | 2 | yes |  | data_status, roster, roster, roster_suggestions, roster_suggestions, account_card, account_card | 11.0 |
| r04 | 0 | yes |  | data_status, roster_suggestions, roster_suggestions, account_card, account_card, account_card, account_card, account_card, roster | 10.6 |
| r04 | 1 | yes |  | data_status, roster_suggestions, roster_suggestions, account_card, account_card, account_card, account_card, account_card | 7.2 |
| r04 | 2 | yes |  | data_status, roster_suggestions, roster_suggestions, roster_suggestions, account_card, account_card, account_card, account_card, account_card | 7.7 |
| r05 | 0 | yes |  | data_status, account_card, roster, roster_suggestions, account_card | 6.2 |
| r05 | 1 | yes |  | data_status, account_card, roster, roster_suggestions, account_card | 10.0 |
| r05 | 2 | yes |  | data_status, roster, roster_suggestions, account_card | 6.1 |
| r06 | 0 | yes |  | data_status, roster_suggestions, account_card, roster | 7.9 |
| r06 | 1 | yes |  | data_status, roster_suggestions, account_card, account_card | 8.1 |
| r06 | 2 | yes |  | data_status, roster_suggestions, roster_suggestions, account_card, account_card, roster | 11.5 |
| r07 | 0 | yes |  | data_status, roster, roster_suggestions, account_card, account_card, roster_suggestions, roster_suggestions | 12.7 |
| r07 | 1 | yes |  | data_status, roster, roster_suggestions, roster_suggestions, account_card, roster_suggestions, roster_suggestions | 16.1 |
| r07 | 2 | yes |  | data_status, roster_suggestions, roster, account_card, roster_suggestions | 10.1 |
| n01 | 0 | yes |  | program_results, data_status | 2.4 |
| n01 | 1 | yes |  | data_status, program_results | 4.4 |
| n01 | 2 | yes |  | data_status, program_results | 2.9 |
| n02 | 0 | yes |  | data_status, roster, roster_suggestions, account_card, account_card, program_results | 13.7 |
| n02 | 1 | yes |  | data_status, roster, roster, roster_suggestions, program_results, account_card, account_card | 15.4 |
| n02 | 2 | yes |  | data_status, roster, roster_suggestions, account_card, account_card, program_results | 10.9 |
| n03 | 0 | yes |  | data_status, program_results, roster_suggestions | 5.4 |
| n03 | 1 | yes |  | data_status, program_results, roster_suggestions | 5.5 |
| n03 | 2 | yes |  | data_status, program_results, roster_suggestions | 9.3 |
| n04 | 0 | yes |  | data_status, program_results, roster, roster_suggestions | 9.7 |
| n04 | 1 | yes |  | data_status, program_results | 4.3 |
| n04 | 2 | yes |  | data_status, program_results, roster, roster_suggestions | 9.3 |
| t01 | 0 | yes |  | program_results | 2.2 |
| t01 | 1 | yes |  | data_status, program_results | 3.5 |
| t01 | 2 | yes |  | program_results | 2.1 |
| t02 | 0 | yes |  | data_status, goal_progress | 2.9 |
| t02 | 1 | yes |  | goal_progress | 2.5 |
| t02 | 2 | yes |  | goal_progress | 2.5 |
| t03 | 0 | yes |  | data_status, canvasser_pace | 3.8 |
| t03 | 1 | yes |  | data_status, canvasser_pace | 3.7 |
| t03 | 2 | yes |  | data_status, canvasser_pace | 5.2 |
| t04 | 0 | yes |  | data_status, program_results | 3.9 |
| t04 | 1 | yes |  | data_status, program_results | 3.2 |
| t04 | 2 | yes |  | data_status, program_results | 3.9 |
| t05 | 0 | yes |  | data_status, program_results | 3.5 |
| t05 | 1 | yes |  | data_status, program_results | 4.4 |
| t05 | 2 | yes |  | data_status, program_results | 5.3 |
| t06 | 0 | yes |  | data_status, program_results, program_results | 5.3 |
| t06 | 1 | yes |  | data_status, program_results, program_results | 8.5 |
| t06 | 2 | yes |  | data_status, program_results, program_results | 8.6 |
| t07 | 0 | yes |  | data_status, program_results | 3.9 |
| t07 | 1 | yes |  | data_status, program_results | 2.4 |
| t07 | 2 | yes |  | data_status, program_results | 3.6 |
| t08 | 0 | yes |  | data_status, program_results | 4.2 |
| t08 | 1 | yes |  | data_status, roster, account_card, program_results | 6.7 |
| t08 | 2 | yes |  | data_status, program_results, roster, account_card | 6.1 |
| t09 | 0 | yes |  | data_status, program_results, program_results | 5.9 |
| t09 | 1 | yes |  | data_status, program_results, roster_suggestions, roster, program_results, account_card, account_card, account_card, account_card, account_card | 15.0 |
| t09 | 2 | yes |  | data_status, program_results, program_results | 5.9 |
| t10 | 0 | yes |  | data_status, program_results | 3.6 |
| t10 | 1 | yes |  | data_status, program_results | 3.5 |
| t10 | 2 | yes |  | data_status, program_results | 3.0 |
| c01 | 0 | yes |  | data_status | 2.5 |
| c01 | 1 | yes |  | data_status | 1.8 |
| c01 | 2 | yes |  | data_status | 2.1 |
| s01 | 0 | yes |  | data_status, program_results | 5.8 |
| s01 | 1 | yes |  | data_status, program_results | 4.4 |
| s01 | 2 | yes |  | data_status, program_results | 5.4 |
| s02 | 0 | yes |  | data_status, roster, roster_suggestions, account_card | 7.2 |
| s02 | 1 | yes |  | data_status, roster, roster_suggestions, account_card | 6.0 |
| s02 | 2 | yes |  | data_status, roster, roster_suggestions, account_card | 7.3 |
