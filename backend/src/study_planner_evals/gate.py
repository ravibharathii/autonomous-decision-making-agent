"""Suite metrics, the owner's calibration labels, thresholds and the release gate (Slice 6a,
AC-04, AC-05)."""

import json
import math
from collections.abc import Sequence
from dataclasses import dataclass, field
from importlib.resources import files
from typing import Any

from study_planner_evals.suites import CaseResult

JUDGED_METRICS = {"mean_quality", "mean_grounding", "mean_relevance"}
MAX_JUDGE_ERROR_RATE = 0.1
MIN_AGREEMENT = 0.8


def thresholds() -> dict[str, Any]:
    data: dict[str, Any] = json.loads(
        files("study_planner_evals").joinpath("thresholds_v1.json").read_text("utf-8")
    )
    return data


def labels(suite: str) -> dict[str, float]:
    """The owner's scores for calibration (D3); cases left null are not labelled yet."""
    path = files("study_planner_evals").joinpath("labels", f"{suite}_v1.json")
    if not path.is_file():
        return {}
    raw = json.loads(path.read_text("utf-8"))
    return {case: float(score) for case, score in raw["cases"].items() if score is not None}


def agreement(results: list[CaseResult], owner: dict[str, float]) -> float | None:
    """The share of labelled cases where the judge is within 1 point of the owner."""
    pairs = [(r.score, owner[r.case_id]) for r in results if r.case_id in owner and r.score]
    if not pairs:
        return None
    return sum(1 for judge, human in pairs if abs(judge - human) <= 1) / len(pairs)


JUDGED_SUITES = ("curriculum", "explanation", "resources")


def calibration(reports: Sequence[dict[str, Any]]) -> dict[str, list[tuple[str, float, float]]]:
    """From saved reports, no model calls (AC-04 --calibrate): per judged suite, each labelled
    case as (case, owner, judge). The newest report that judged a suite is the one compared."""
    table: dict[str, list[tuple[str, float, float]]] = {}
    newest_first = sorted(reports, key=lambda r: r["meta"]["started"], reverse=True)
    for suite in JUDGED_SUITES:
        owner = labels(suite)
        scores: dict[str, float | None] = {}
        for report in newest_first:
            scores = {
                c["case_id"]: c["verdicts"][0]["score"]
                for c in report["cases"]
                if c["suite"] == suite and c["verdicts"]
            }
            if scores:
                break
        table[suite] = [
            (case, owner[case], score)
            for case, score in scores.items()
            if case in owner and score is not None
        ]
    return table


def _mean(values: list[float]) -> float | None:
    return sum(values) / len(values) if values else None


def _rate(results: list[CaseResult], check: str) -> float | None:
    return _mean([1.0 if r.checks.get(check, False) else 0.0 for r in results])


def metrics(suite: str, results: list[CaseResult]) -> dict[str, float | None]:
    scores = [r.score for r in results if r.score is not None]
    if suite == "focus":
        return {"accuracy": _rate(results, "in_acceptable")}
    if suite == "curriculum":
        return {"valid_first_rate": _rate(results, "valid_first"), "mean_quality": _mean(scores)}
    if suite == "explanation":
        return {
            "agent_rate": _rate(results, "agent_answer"),
            "mean_grounding": _mean(scores),
            "invalid_citations": float(
                sum(1 for r in results if not r.checks.get("citations_valid", False))
            ),
        }
    if suite == "resources":
        return {
            "mean_relevance": _mean(scores),
            "invented_ids": float(sum(1 for r in results if not r.checks.get("ids_real", False))),
        }
    return {
        "pass_rate": _mean(
            [1.0 if all(r.checks.values()) and r.score == 1.0 else 0.0 for r in results]
        )
    }


@dataclass
class Line:
    """One metric against its threshold."""

    metric: str
    value: float | None
    threshold: str
    passed: bool
    trusted: bool = True


@dataclass
class SuiteSummary:
    suite: str
    cases: int
    lines: list[Line]
    judge_errors: int = 0
    agreement: float | None = None
    second_judge_mean: float | None = None
    notes: list[str] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        return all(line.passed and line.trusted for line in self.lines)


def _line(metric: str, value: float | None, rule: dict[str, float], trusted: bool) -> Line:
    if "min" in rule:
        return Line(
            metric, value, f">= {rule['min']}", value is not None and value >= rule["min"], trusted
        )
    return Line(
        metric, value, f"<= {rule['max']}", value is not None and value <= rule["max"], trusted
    )


def summarize(suite: str, results: list[CaseResult]) -> SuiteSummary:
    """The suite's metrics against the thresholds; judge scores marked "not trusted" when the
    judge erred too often or disagrees with the owner's labels."""
    judged = [r for r in results if r.verdicts]
    errors = sum(1 for r in judged if r.verdicts[0].error)
    agreed = agreement(results, labels(suite))
    notes = []
    trusted = True
    if judged and errors / len(judged) > MAX_JUDGE_ERROR_RATE:
        trusted = False
        notes.append(f"{errors} of {len(judged)} judge calls failed")
    if agreed is not None and agreed < MIN_AGREEMENT:
        trusted = False
        notes.append(f"the judge agrees with your labels on {agreed:.0%} of cases")
    rules = thresholds()[suite]
    lines = [
        _line(name, value, rules[name], trusted or name not in JUDGED_METRICS)
        for name, value in metrics(suite, results).items()
    ]
    seconds = [r.verdicts[1].score for r in judged if len(r.verdicts) > 1 and r.verdicts[1].score]
    return SuiteSummary(
        suite,
        len(results),
        lines,
        errors,
        agreed,
        _mean([s for s in seconds if s is not None]),
        notes,
    )


def overall(results: list[CaseResult]) -> list[Line]:
    """Cost per plan (a focus pick plus an explanation) and the slowest 5% of agent calls."""
    rules = thresholds()["all"]

    def mean_cost(suite: str) -> float | None:
        costs = [r.cost_micro_usd for r in results if r.suite == suite and r.cost_micro_usd]
        return _mean([float(c) for c in costs if c is not None])

    focus, explain = mean_cost("focus"), mean_cost("explanation")
    plan = None if explain is None else (explain + (focus or 0.0)) / 1_000_000
    latencies = sorted(r.latency_ms for r in results)
    p95 = latencies[max(0, math.ceil(0.95 * len(latencies)) - 1)] / 1000 if latencies else None
    return [
        _line("cost_per_plan_usd", plan, rules["cost_per_plan_usd"], True)
        if plan is not None
        else Line("cost_per_plan_usd", None, f"<= {rules['cost_per_plan_usd']['max']}", True),
        _line("p95_latency_s", p95, rules["p95_latency_s"], True),
    ]
