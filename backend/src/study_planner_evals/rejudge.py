"""Re-judge saved answers with the current rubrics (Slice 6a, D3).

The agents do not run again: the owner's calibration labels describe particular answers, so a
new rubric must be measured on those same answers. Reports saved before the judge's evidence
was kept are rebuilt from the dataset (curriculum, resources); explanations need their cited
passages, which only a newer report holds.
"""

import time
from collections.abc import Sequence
from typing import Any

from study_planner_evals.datasets import load
from study_planner_evals.judge import Judge, Verdict
from study_planner_evals.suites import CaseResult


def evidence(row: dict[str, Any]) -> dict[str, Any]:
    """What the judge reads for a saved case."""
    if row.get("evidence"):
        return dict(row["evidence"])
    suite, answer = row["suite"], row["answer"]
    if suite == "explanation":
        raise ValueError(f"{row['case_id']}: no saved passages; rerun the explanation suite")
    inputs = {case["id"]: case for case in load(suite)}[row["case_id"]]
    if suite == "curriculum":
        return {
            "subject": inputs["subject_name"],
            "learner_goal": inputs["goal"],
            "notes": inputs.get("notes", ""),
            "topics": answer["topics"],
        }
    return {
        "subject": inputs["subject_name"],
        "topic": inputs["topic_title"],
        "learner_goal": inputs["goal"],
        "picks": answer["picks"],
    }


def newest_rows(reports: Sequence[dict[str, Any]], suite: str) -> list[dict[str, Any]]:
    """The suite's cases from the newest report that ran it."""
    for report in sorted(reports, key=lambda r: r["meta"]["started"], reverse=True):
        rows = [c for c in report["cases"] if c["suite"] == suite]
        if rows:
            return rows
    return []


def _result(row: dict[str, Any]) -> CaseResult:
    fields = {**row, "verdicts": [Verdict(**v) for v in row["verdicts"]]}
    fields.setdefault("evidence", None)
    return CaseResult(**fields)


def rejudge(
    reports: Sequence[dict[str, Any]],
    suites: Sequence[str],
    judges: Sequence[Judge],
    pace: float = 0.0,
) -> list[CaseResult]:
    """Each judged case's saved evidence, judged again; answers, checks and costs kept."""
    results: list[CaseResult] = []
    first = True
    for suite in suites:
        for row in newest_rows(reports, suite):
            result = _result(row)
            if row["verdicts"] or row.get("evidence"):
                result.evidence = evidence(row)
                if pace and not first:
                    time.sleep(pace)
                first = False
                result.verdicts = [judge.judge(suite, result.evidence) for judge in judges]
            results.append(result)
    return results
