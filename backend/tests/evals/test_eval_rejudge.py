"""Slice 6a, D3: re-judge saved answers with the current rubrics, so the owner's labels still
describe the answers being judged (the agents never run again)."""

import json
from pathlib import Path
from typing import Any

import pytest

from study_planner_evals import __main__ as cli
from study_planner_evals import rejudge
from study_planner_evals.judge import RUBRIC_VERSIONS, Verdict
from study_planner_evals.suites import EvalContext
from study_planner_evals.wiring import build_context


class CountingJudge:
    model_id = "counting-judge"

    def __init__(self) -> None:
        self.seen: list[tuple[str, dict[str, Any]]] = []

    def judge(self, suite: str, evidence: dict[str, Any]) -> Verdict:
        self.seen.append((suite, evidence))
        return Verdict(self.model_id, 3.0, "Re-judged.")


def row(suite: str, case_id: str, **changes: Any) -> dict[str, Any]:
    base = {
        "suite": suite,
        "case_id": case_id,
        "checks": {"ok": True},
        "answer": {},
        "verdicts": [{"model_id": "old", "score": 5.0, "reason": "v1", "error": None}],
        "latency_ms": 1200,
        "input_tokens": 10,
        "output_tokens": 5,
        "cost_micro_usd": 70,
        "error": None,
        "evidence": {"saved": case_id},
    }
    return base | changes


def report(started: str, *rows: dict[str, Any]) -> dict[str, Any]:
    return {"meta": {"started": started, "run_id": f"run-{started}"}, "cases": list(rows)}


def test_saved_evidence_is_judged_again_and_the_answers_are_kept() -> None:
    judge = CountingJudge()
    old = report("2026-11-23T10:00", row("explanation", "e1", evidence={"stale": True}))
    new = report(
        "2026-11-23T12:00",
        row("explanation", "e1"),
        row("explanation", "fallback", verdicts=[], evidence=None),
    )

    results = rejudge.rejudge([old, new], ["explanation"], (judge,), pace=0)

    assert judge.seen == [("explanation", {"saved": "e1"})]  # the newest report wins
    first, fallback = results
    assert first.verdicts == [Verdict("counting-judge", 3.0, "Re-judged.")]
    assert (first.latency_ms, first.cost_micro_usd, first.checks) == (1200, 70, {"ok": True})
    assert fallback.verdicts == []  # a fallback answer was never judged and still is not


def test_reports_saved_before_evidence_was_kept_are_rebuilt_from_the_dataset() -> None:
    judge = CountingJudge()
    topics = [{"topic_id": "t", "title": "T", "prerequisites": []}]
    picks = [{"kind": "video", "title": "V", "source": "S", "reason": "R"}]
    curriculum = row("curriculum", "curriculum-01", answer={"topics": topics})
    resources = row("resources", "resources-01", answer={"picks": picks})
    for old in (curriculum, resources):
        del old["evidence"]

    rejudge.rejudge([report("x", curriculum, resources)], ["curriculum", "resources"], (judge,))

    (_, built_curriculum), (_, built_resources) = judge.seen
    assert built_curriculum["subject"] == "Kubernetes operators"
    assert built_curriculum["topics"] == topics
    assert built_resources["topic"] == "Agent Fundamentals"
    assert built_resources["picks"] == picks


def test_an_explanation_without_its_passages_cannot_be_judged_again() -> None:
    old = row("explanation", "explanation-01")
    del old["evidence"]

    with pytest.raises(ValueError, match="rerun the explanation suite"):
        rejudge.rejudge([report("x", old)], ["explanation"], (CountingJudge(),))


def test_judge_calls_are_paced(monkeypatch: pytest.MonkeyPatch) -> None:
    waits: list[float] = []
    monkeypatch.setattr(rejudge.time, "sleep", waits.append)
    rows = [row("resources", f"r{i}") for i in range(3)]

    rejudge.rejudge([report("x", *rows)], ["resources"], (CountingJudge(),), pace=12)

    assert waits == [12.0, 12.0]


def test_the_command_writes_a_report_with_the_current_rubrics(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(rejudge.time, "sleep", lambda seconds: None)
    saved = report("2026-11-23T12:00", row("resources", "r1"))
    saved["meta"] |= {"model_id": cli.SHORT_NAMES["haiku"], "prices_as_of": "2026-11-20"}
    source = tmp_path / "saved.json"
    source.write_text(json.dumps(saved))
    built: list[str] = []

    def fake_builder(model_id: str, fake: bool, env: Any, run_id: str) -> EvalContext:
        built.append(model_id)
        return build_context(model_id, True, env, run_id)

    out = tmp_path / "out"
    code = cli.main(
        ["--rejudge", str(source), "--suite", "resources", "--fake", "--results-dir", str(out)],
        {},
        fake_builder,
    )

    written = json.loads(next(out.glob("*.json")).read_text())
    assert code == 0 and built == [cli.SHORT_NAMES["haiku"]]  # the model under test is kept
    assert written["meta"]["rejudged_from"] == ["run-2026-11-23T12:00"]
    assert written["meta"]["rubrics"] == RUBRIC_VERSIONS
    assert written["cases"][0]["verdicts"][0]["reason"] == "A fixed verdict for offline runs."
    assert [s["suite"] for s in written["suites"]] == ["resources"]


def test_a_suite_comes_from_the_newest_report_that_ran_it() -> None:
    older = report("2026-11-23T10:00", row("resources", "r1"))
    newer = report("2026-11-23T12:00", row("explanation", "e1"))

    assert [r["case_id"] for r in rejudge.newest_rows([newer, older], "resources")] == ["r1"]
    assert rejudge.newest_rows([newer, older], "curriculum") == []
