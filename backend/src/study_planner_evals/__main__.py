"""`python -m study_planner_evals`: run the evaluation suites (Slice 6a, AC-02).

--model haiku|qwen|nova|gpt-oss|deepseek|mistral|kimi or a catalog model ID (default: the
        catalog default)
--suite <name>  one suite (repeatable); default: all five
--gate          exit 1 when any suite or overall line fails
--fake          fake agents and a fake judge, no network: proves the harness works ($0)
--calibrate R.. your labels against the judge's scores in saved reports, no model calls
--rejudge R..   the saved answers judged again with the current rubrics; the agents do not run
"""

import argparse
import json
import os
import subprocess
import sys
import time
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

from study_planner_api import curriculum_generator, explainer, focus, resources
from study_planner_api.model_catalog import UnknownModelError, catalog_model, default_model
from study_planner_evals.datasets import DATASET_VERSIONS, SUITES, load, validate
from study_planner_evals.gate import (
    JUDGED_SUITES,
    SuiteSummary,
    calibration,
    overall,
    summarize,
    thresholds,
)
from study_planner_evals.judge import RUBRIC_VERSIONS
from study_planner_evals.rejudge import rejudge
from study_planner_evals.report import build, calibration_markdown, markdown, write
from study_planner_evals.suites import CaseResult, EvalContext, run_case

SHORT_NAMES = {
    "haiku": "us.anthropic.claude-haiku-4-5-20251001-v1:0",
    "qwen": "qwen.qwen3-235b-a22b-2507-v1:0",
    "nova": "us.amazon.nova-2-lite-v1:0",
    "gpt-oss": "openai.gpt-oss-120b-1:0",
    "deepseek": "deepseek.v3.2",
    "mistral": "mistral.mistral-large-3-675b-instruct",
    "kimi": "moonshotai.kimi-k2.5",
}
RESULTS_DIR = Path(__file__).resolve().parents[2] / "evals" / "results"

ContextBuilder = Callable[[str, bool, Mapping[str, str], str], EvalContext]


def model_id(name: str | None) -> str:
    chosen = SHORT_NAMES.get(name or "", name) or default_model().model_id
    catalog_model(chosen)  # raises UnknownModelError for a model the app does not offer
    return chosen


def _commit() -> str:
    try:
        out = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True, check=True
        )
        return out.stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


def prompt_versions() -> dict[str, str]:
    return {
        "focus": focus.PROMPT_VERSION,
        "curriculum": curriculum_generator.PROMPT_VERSION,
        "explainer": explainer.PROMPT_VERSION,
        "resources": resources.PROMPT_VERSION,
    }


def run(
    suites: Sequence[str], ctx: EvalContext, meta: dict[str, Any], pace: float = 0.0
) -> tuple[dict[str, Any], str, bool]:
    results: list[CaseResult] = []
    summaries = []
    first = True
    for suite in suites:
        cases = load(suite)
        problems = validate(suite, cases)
        if problems:
            raise ValueError(f"{suite}: " + "; ".join(problems))
        suite_results = []
        for case in cases:
            if pace and not first:
                time.sleep(pace)
            first = False
            result = run_case(suite, case, ctx)
            suite_results.append(result)
            mark = "ok" if all(result.checks.values()) else "FAIL"
            print(f"  {suite} {case['id']}: {mark} score={result.score}", flush=True)
        summaries.append(summarize(suite, suite_results, {meta.get("run_id", "")}))
        results.extend(suite_results)
    return _report(summaries, results, meta)


def _report(
    summaries: list[SuiteSummary], results: list[CaseResult], meta: dict[str, Any]
) -> tuple[dict[str, Any], str, bool]:
    totals = overall(results)
    report = build(meta, summaries, totals, results)
    return report, markdown(report, summaries, totals), report["passed"]


def _meta(run_id: str, chosen: str, ctx: EvalContext, fake: bool, pace: float) -> dict[str, Any]:
    return {
        "run_id": run_id,
        "started": datetime.now(UTC).isoformat(timespec="seconds"),
        "commit": _commit(),
        "model_id": chosen,
        "fake": fake,
        "judges": [judge.model_id for judge in ctx.judges],
        "rubrics": RUBRIC_VERSIONS,
        "datasets": DATASET_VERSIONS,
        "thresholds": thresholds()["version"],
        "prompts": prompt_versions(),
        "prices_as_of": ctx.prices.as_of if ctx.prices else None,
        "pace_s": pace,
    }


def _rejudge(
    args: argparse.Namespace, env: Mapping[str, str], build_context: ContextBuilder
) -> tuple[dict[str, Any], str, bool]:
    reports = [json.loads(path.read_text()) for path in args.rejudge]
    newest = max(reports, key=lambda r: r["meta"]["started"])
    chosen = newest["meta"]["model_id"]  # the model whose answers are judged
    run_id = str(uuid4())
    ctx = build_context(chosen, args.fake, env, run_id)
    suites = args.suite or JUDGED_SUITES
    results = rejudge(reports, suites, ctx.judges, args.pace)
    answers = {r["meta"]["run_id"] for r in reports}  # re-judged answers are the saved ones
    summaries = [summarize(s, [r for r in results if r.suite == s], answers) for s in suites]
    meta = _meta(run_id, chosen, ctx, args.fake, args.pace)
    meta["rejudged_from"] = [r["meta"]["run_id"] for r in reports]
    return _report(summaries, results, meta)


def main(argv: Sequence[str], env: Mapping[str, str], build_context: ContextBuilder) -> int:
    parser = argparse.ArgumentParser(prog="run-evals")
    parser.add_argument("--model")
    parser.add_argument("--suite", action="append", choices=SUITES)
    parser.add_argument("--gate", action="store_true")
    parser.add_argument("--fake", action="store_true")
    parser.add_argument("--pace", type=float, default=0.0)
    parser.add_argument("--results-dir", type=Path, default=RESULTS_DIR)
    parser.add_argument("--calibrate", nargs="+", type=Path, metavar="REPORT")
    parser.add_argument("--rejudge", nargs="+", type=Path, metavar="REPORT")
    args = parser.parse_args(argv)
    if args.calibrate:
        reports = [json.loads(path.read_text()) for path in args.calibrate]
        print(calibration_markdown(calibration(reports)))
        return 0
    if args.rejudge:
        report, text, passed = _rejudge(args, env, build_context)
    else:
        try:
            chosen = model_id(args.model)
        except UnknownModelError:
            print(f"Unknown model '{args.model}'", file=sys.stderr)
            return 2
        run_id = str(uuid4())
        ctx = build_context(chosen, args.fake, env, run_id)
        meta = _meta(run_id, chosen, ctx, args.fake, args.pace)
        report, text, passed = run(args.suite or SUITES, ctx, meta, args.pace)
    path = write(report, text, args.results_dir)
    print(text)
    print(f"report: {path}")
    return 1 if args.gate and not passed else 0


if __name__ == "__main__":  # pragma: no cover - the wiring below is exercised by run-evals.sh
    from study_planner_evals.wiring import build_context

    sys.exit(main(sys.argv[1:], os.environ, build_context))
