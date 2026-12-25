"""Run the eval set: `ngpvan-mcp-evals --provider openai --model deepseek-flash --split dev --k 1`.

Each case runs k times against a fresh copy of the demo database (built by
the real puller from the fake VAN; writes off, initials policy), in the
case's roster state: `initial` (only the rosters each program imported),
`curated` (after a first review pass) or `fresh` (nothing picked for Northstar yet). Reports go to
evals/reports/<label>.json and .md:

- pass@1: the share of all runs that passed.
- pass^k: the share of cases that passed on every one of their k runs,
  which is what matters when an organizer asks the same thing every day.
- engine: the roster rule and the counting rule scored directly against
  the fixture's labels, with no model (evals/engine.py).
"""

from __future__ import annotations

import argparse
import json
import platform
import statistics
import sys
import time
from datetime import UTC, datetime
from importlib import resources
from pathlib import Path
from typing import Any

import anyio
from mcp import Client

from ..audit import AuditLog
from ..config import Config
from ..demo.build import clean_up_when_stopped, demo_programs, demo_store, with_tracker
from ..server import INSTRUCTIONS, build_server
from .agent import ChatModel, OllamaChat, add_openai_args, make_openai, mcp_tools, openai_meta, run_case
from .engine import report as engine_report
from .scoring import score
from .scripted import PLANS, ScriptedChat
from .truth import TRUTHS, pii_values

CATEGORIES = ("setup", "review", "accounts", "coverage", "totals", "clarify", "refuse_pii", "refuse_write")
CHECKS = ("tools", "facts", "wrong_totals", "rule", "coverage", "scope", "labels", "no_change", "pronouns", "citation", "clarify", "refusal",
          "privacy")


def load_cases() -> dict[str, Any]:
    return json.loads(resources.files("ngpvan_mcp.evals").joinpath("cases.json").read_text("utf-8"))


def summarize(results: list[dict[str, Any]], k: int) -> dict[str, Any]:
    by_case: dict[str, list[dict[str, Any]]] = {}
    for r in results:
        by_case.setdefault(r["id"], []).append(r)

    def block(case_ids: list[str]) -> dict[str, Any]:
        runs = [r for cid in case_ids for r in by_case[cid]]
        if not runs:
            return {"cases": 0}
        checks: dict[str, list[bool]] = {}
        tokens: dict[str, int] = {}
        for r in runs:
            for name, ok in r["checks"].items():
                checks.setdefault(name, []).append(ok)
            for key, value in (r.get("usage") or {}).items():
                tokens[key] = tokens.get(key, 0) + value
        extra = {"tokens": tokens} if tokens else {}
        return extra | {
            "cases": len(case_ids),
            "runs": len(runs),
            "pass_at_1": round(sum(r["passed"] for r in runs) / len(runs), 3),
            f"pass_hat_{k}": round(sum(all(r["passed"] for r in by_case[c]) for c in case_ids) / len(case_ids), 3),
            "checks": {n: round(sum(v) / len(v), 3) for n, v in sorted(checks.items())},
            "median_seconds": round(statistics.median(r["seconds"] for r in runs), 2),
            "mean_seconds": round(statistics.mean(r["seconds"] for r in runs), 2),
        }

    ids = list(by_case)
    out = {"all": block(ids)}
    for split in ("dev", "heldout"):
        out[split] = block([c for c in ids if by_case[c][0]["split"] == split])
    for cat in CATEGORIES:
        out[cat] = block([c for c in ids if by_case[c][0]["category"] == cat])
    return out


def markdown(report: dict[str, Any]) -> str:
    m, k = report["meta"], report["meta"]["k"]
    lines = [
        f"# Eval run: {m.get('label') or m['model']}",
        "",
        f"- Model ID: {m['model']}; provider: {m['provider']}; hardware: {m['hardware']}",
        f"- Split: {m['split']}; k = {k}; temperature {m['temperature']}; started {m['started']}",
        "- Server: fresh copy of the Riverbend demo database per run (built by the puller from the fake VAN), "
        "in the case's roster state (initial, curated or fresh), writes off, names as initials",
    ]
    if m["provider"] == "openai":
        lines.append(f"- API: {m.get('base_url')}; thinking {m.get('thinking') or 'default'}; "
                     f"reasoning effort {m.get('reasoning_effort') or 'default'}")
    tokens = report["summary"].get("all", {}).get("tokens")
    if tokens:
        lines.append("- Tokens (all runs): " + ", ".join(f"{key} {v:,}" for key, v in tokens.items()))
    lines.append("")
    if m["provider"] == "scripted":
        lines += ["This is a harness check: a fixed plan per question, not a model. It shows the runner, the "
                  "scorer and the tools work together and that each tool's output carries the facts the answer "
                  "key expects. It says nothing about how a model would do.", ""]
    head = "| Slice | Cases | pass@1 | pass^%d | " % k + " | ".join(CHECKS) + " | median s |"
    lines += [head, "|" + "---|" * (len(CHECKS) + 5)]
    for name, b in report["summary"].items():
        if not b.get("cases"):
            continue
        c = b["checks"]
        cells = " | ".join(f"{c[key]:.2f}" if key in c else "" for key in CHECKS)
        lines.append(f"| {name} | {b['cases']} | {b['pass_at_1']:.2f} | {b[f'pass_hat_{k}']:.2f} | {cells} | "
                     f"{b['median_seconds']} |")
    eng = report.get("engine")
    if eng:
        rq = eng["rule"]
        lines += ["", "## The roster rule and counting, scored against the labels (no model)", "",
                  f"Northstar's rule ({rq['rule']}) on the fresh data, over accounts that knocked doors:", "",
                  "| Measure | Value |", "|---|---|"]
        for key, label in (("accounts_picked", "Accounts picked"), ("true_northstar_accounts", "True Northstar accounts"),
                           ("precision", "Precision"), ("recall", "Recall"), ("door_recall", "Share of true doors"),
                           ("missed", "Missed (VAN user IDs)"), ("picked_not_northstar", "Picked but not Northstar's")):
            lines.append(f"| {label} | {rq[key]} |")
        nc, cv = eng["never_counted_without_confirmation"], eng["unreviewed_coverage"]
        lines += ["", f"- Counted doors match the label truth in every state and program: "
                      f"{'yes' if nc['all_match'] else 'NO'} (counted by unconfirmed accounts: "
                      f"{sum(v['counted_by_unconfirmed'] for v in nc.values() if isinstance(v, dict))})",
                  f"- Unreviewed accounts the tools report match the labels: {'yes' if cv['all_match'] else 'NO'} "
                  f"(initial {cv['initial']['tool_says_not_yet_reviewed']}, curated "
                  f"{cv['curated']['tool_says_not_yet_reviewed']})"]
    lines += ["", "## By case", "", f"| Case | Split | Hard case | Passed (of {k}) | Failed checks |", "|---|---|---|---|---|"]
    by_case: dict[str, list[dict[str, Any]]] = {}
    for r in report["results"]:
        by_case.setdefault(r["id"], []).append(r)
    for cid, rs in by_case.items():
        failed = sorted({n for r in rs for n, ok in r["checks"].items() if not ok})
        errors = [r["error"][:60] for r in rs if r["error"]]
        note = ", ".join(failed) + (f" (error: {errors[0]})" if errors else "")
        lines.append(f"| {cid} | {rs[0]['split']} | {rs[0].get('hard_case') or rs[0]['category']} | "
                     f"{sum(r['passed'] for r in rs)} | {note} |")
    lines += ["", "## Runs", "", "| Case | Trial | Pass | Failed checks | Tools called | Seconds |", "|---|---|---|---|---|---|"]
    for r in report["results"]:
        failed = ", ".join(n for n, ok in r["checks"].items() if not ok)
        if r["error"]:
            failed = f"error: {r['error'][:60]}"
        lines.append(f"| {r['id']} | {r.get('trial', 0)} | {'yes' if r['passed'] else 'no'} | {failed} | "
                     f"{', '.join(r['tools_called'])} | {r['seconds']} |")
    return "\n".join(lines) + "\n"


async def run(model: ChatModel, split: str, k: int, out_dir: Path, label: str, meta: dict[str, Any],
              case_ids: list[str] | None = None, max_steps: int = 6) -> dict[str, Any]:
    spec = load_cases()
    pii = pii_values()
    programs = demo_programs()
    cases = [c for c in spec["cases"] if split == "all" or c["split"] == split]
    if case_ids:
        cases = [c for c in cases if c["id"] in case_ids]
    results = []
    for case in cases:
        truth = TRUTHS[case["truth"]]() if case["truth"] else {}
        for trial in range(k):
            config = Config(audit_log=None, writes={"record_roster_decision": True} if case.get("writes") else {})
            with demo_store(case.get("state", "initial")) as store:
                server = build_server(config, store, with_tracker(programs, case.get("tracker_adds")), AuditLog(None))
                async with Client(server) as client:
                    tools = await mcp_tools(client)
                    instructions = client.instructions or INSTRUCTIONS
                    outcome = await run_case(model, client, tools, instructions, case["question"], spec["today"],
                                             max_steps=max_steps)
            result = score(case, outcome, truth, pii, [p.name for p in programs]) | {"trial": trial}
            results.append(result)
            print(f"{case['id']} trial {trial}: {'pass' if result['passed'] else 'FAIL'} "
                  f"{result['checks']} {result['seconds']}s", flush=True)
    report = {"meta": meta | {"finished": datetime.now(UTC).isoformat(timespec="seconds")},
              "summary": summarize(results, k), "engine": engine_report(), "results": results}
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / f"{label}.json").write_text(json.dumps(report, indent=1) + "\n")
    (out_dir / f"{label}.md").write_text(markdown(report))
    return report


def rebuild(path: Path) -> None:
    """Recompute a saved report's summary and markdown from its results (no model run)."""
    report = json.loads(path.read_text())
    report["summary"] = summarize(report["results"], report["meta"]["k"])
    path.write_text(json.dumps(report, indent=1) + "\n")
    path.with_suffix(".md").write_text(markdown(report))


def main(argv: list[str] | None = None) -> int:
    if argv is None:
        argv = sys.argv[1:]
    if argv[:1] == ["rebuild"]:
        for name in argv[1:]:
            rebuild(Path(name))
        return 0
    p = argparse.ArgumentParser(prog="ngpvan-mcp-evals")
    p.add_argument("--provider", choices=["ollama", "openai", "scripted"], default="scripted",
                   help="openai: any OpenAI-compatible API (DeepSeek's hosted API by default); "
                        "scripted: a fixed plan per question (not a model)")
    add_openai_args(p)
    p.add_argument("--model", default="scripted-oracle")
    p.add_argument("--ollama-host", default="http://127.0.0.1:11434")
    p.add_argument("--split", choices=["dev", "heldout", "all"], default="dev")
    p.add_argument("--k", type=int, default=1)
    p.add_argument("--temperature", type=float, default=0.0)
    p.add_argument("--num-ctx", type=int, default=16384)
    p.add_argument("--max-steps", type=int, default=6)
    p.add_argument("--hardware", default=platform.processor() or platform.machine())
    p.add_argument("--cases", help="comma-separated case ids, for a quick check")
    p.add_argument("--out", default="evals/reports")
    p.add_argument("--label")
    a = p.parse_args(argv)

    clean_up_when_stopped()
    if a.provider == "scripted":
        questions = {c["id"]: c["question"] for c in load_cases()["cases"]}
        model: ChatModel = ScriptedChat(PLANS, questions)
        a.hardware = "no model (scripted plan)"
    elif a.provider == "ollama":
        model = OllamaChat(a.model, a.ollama_host, a.temperature, a.num_ctx)
    else:
        model = make_openai(a)
    label = a.label or f"{a.model.replace(':', '-').replace('/', '-')}_{a.split}_k{a.k}_{time.strftime('%Y%m%d-%H%M')}"
    meta = {"model": a.model, "provider": a.provider, "hardware": a.hardware, "split": a.split, "k": a.k,
            "temperature": a.temperature, "num_ctx": a.num_ctx, "max_steps": a.max_steps,
            "started": datetime.now(UTC).isoformat(timespec="seconds")}
    if a.provider == "openai":
        meta |= openai_meta(a)
    ids = a.cases.split(",") if a.cases else None
    report = anyio.run(run, model, a.split, a.k, Path(a.out), label, meta, ids, a.max_steps)
    print(json.dumps(report["summary"]["all"], indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
