# Eval reports

Runs of the first version: single lookups against the VAN API. Dev and held out runs of Claude Opus 5.5,
DeepSeek V4.1 Flash and Pro, and Qwen3 14B, and the scripted harness check. `ngpvan-mcp-evals` writes new
reports one folder up, in `evals/reports/`.

The Claude runs used a mode that replayed an outside agent's tool calls. That mode is no longer in the code, so
those two reports can be read but not made again.

The accounts, names and counts in every report are from the made up Riverbend data.
