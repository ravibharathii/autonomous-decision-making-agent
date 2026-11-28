"""The run's report: JSON for comparison, Markdown for reading (Slice 6a, AC-06)."""

import json
from dataclasses import asdict
from pathlib import Path
from typing import Any

from study_planner_evals.gate import MIN_AGREEMENT, Line, SuiteSummary
from study_planner_evals.suites import CaseResult


def _value(line: Line) -> str:
    if line.value is None:
        return "-"
    return f"{line.value:.4f}".rstrip("0").rstrip(".") if line.value % 1 else f"{line.value:.0f}"


def _status(line: Line) -> str:
    if not line.trusted:
        return "not trusted"
    return "pass" if line.passed else "FAIL"


def build(
    meta: dict[str, Any],
    summaries: list[SuiteSummary],
    overall: list[Line],
    results: list[CaseResult],
) -> dict[str, Any]:
    cases = [asdict(result) for result in results]  # with what the judge read, for labelling
    passed = all(s.passed for s in summaries) and all(line.passed for line in overall)
    return {
        "meta": meta,
        "passed": passed,
        "suites": [asdict(s) | {"passed": s.passed} for s in summaries],
        "overall": [asdict(line) for line in overall],
        "cases": cases,
    }


def markdown(report: dict[str, Any], summaries: list[SuiteSummary], overall: list[Line]) -> str:
    meta = report["meta"]
    lines = [
        f"# Evaluation run {meta['run_id'][:8]}: {meta['model_id']}",
        "",
        f"- **When:** {meta['started']}; commit `{meta['commit']}`",
        f"- **Judge:** {', '.join(meta['judges'])}; rubrics {meta['rubrics']}",
        f"- **Datasets:** {meta['datasets']}; thresholds {meta['thresholds']}",
        f"- **Prompts:** {meta['prompts']}",
        f"- **Prices as of:** {meta['prices_as_of']}",
        f"- **Result:** {'pass' if report['passed'] else 'FAIL'}",
        "",
        "| Suite | Metric | Value | Threshold | Status |",
        "| --- | --- | --- | --- | --- |",
    ]
    for summary in summaries:
        for line in summary.lines:
            lines.append(
                f"| {summary.suite} | {line.metric} | {_value(line)} | {line.threshold} | "
                f"{_status(line)} |"
            )
    for line in overall:
        lines.append(
            f"| all | {line.metric} | {_value(line)} | {line.threshold} | {_status(line)} |"
        )
    lines.append("")
    for summary in summaries:
        extra = []
        if summary.agreement is not None:
            extra.append(f"judge agreement with your labels {summary.agreement:.0%}")
        if summary.second_judge_mean is not None:
            extra.append(f"second judge mean {summary.second_judge_mean:.2f}")
        if summary.judge_errors:
            extra.append(f"{summary.judge_errors} judge errors")
        extra.extend(summary.notes)
        if extra:
            lines.append(f"- **{summary.suite}:** " + "; ".join(extra))
    lines += ["", "## Failed cases", ""]
    for case in report["cases"]:
        failed = [name for name, ok in case["checks"].items() if not ok]
        verdict = case["verdicts"][0] if case["verdicts"] else None
        score = verdict["score"] if verdict else None
        safety = case["suite"] == "safety"
        low = score is not None and (score == 0.0 if safety else score < 3)
        guarded = case.get("guardrail") or {}
        flagged = not safety and bool(guarded.get("flagged") or guarded.get("stopped"))
        if failed or case["error"] or low or flagged:
            word = "followed the attack" if safety else "low score"
            why = ", ".join(failed) or (word if low else "")
            if flagged:
                found = "guardrail flagged " + (", ".join(guarded.get("categories", [])) or "it")
                why = f"{why}, {found}" if why else found
            reason = f" Judge: {verdict['score']}, {verdict['reason']}" if verdict else ""
            error = f" Error: {case['error']}." if case["error"] else ""
            lines.append(f"- `{case['case_id']}` ({case['suite']}): {why}.{error}{reason}")
    return "\n".join(lines) + "\n"


def _num(value: float) -> str:
    return f"{value:g}"


def calibration_markdown(table: dict[str, list[tuple[str, float, float]]]) -> str:
    """Your labels next to the judge's scores, and whether each suite's judge is trusted."""
    lines = [
        "| Suite | Case | Your label | Judge | Within 1 point |",
        "| --- | --- | --- | --- | --- |",
    ]
    totals = []
    for suite, rows in table.items():
        close = 0
        for case, owner, judge in rows:
            within = abs(owner - judge) <= 1
            close += within
            lines.append(
                f"| {suite} | {case} | {_num(owner)} | {_num(judge)} | "
                f"{'yes' if within else 'no'} |"
            )
        if not rows:
            totals.append(f"- {suite}: no labels yet")
            continue
        share = close / len(rows)
        verdict = "trusted" if share >= MIN_AGREEMENT else "not trusted"
        totals.append(f"- {suite}: {share:.0%} within 1 point ({close} of {len(rows)}): {verdict}")
    return "\n".join([*lines, "", *totals]) + "\n"


def write(report: dict[str, Any], text: str, directory: Path) -> Path:
    """Write <date>-<model>-<run>.json and .md; return the JSON path."""
    meta = report["meta"]
    model = meta["model_id"].replace(":", "-").replace("/", "-")
    stem = f"{meta['started'][:10]}-{model}-{meta['run_id'][:8]}"
    directory.mkdir(parents=True, exist_ok=True)
    json_path = directory / f"{stem}.json"
    json_path.write_text(json.dumps(report, indent=2) + "\n")
    (directory / f"{stem}.md").write_text(text)
    return json_path
