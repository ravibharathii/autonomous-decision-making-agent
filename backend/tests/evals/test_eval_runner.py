"""Slice 6a: suites, thresholds, calibration, reports and the command (AC-02 to AC-07)."""

import json
import threading
from pathlib import Path
from typing import Any

import pytest

from study_planner_api.course_material import RetrievedChunk
from study_planner_api.curriculum_generator import GenerationRequest, GeneratorResult
from study_planner_api.domain import Curriculum
from study_planner_api.explainer import (
    ActivityExplanation,
    ExplainerResult,
    ExplanationRequest,
    PlanExplanation,
)
from study_planner_api.fake_chooser import FakeActivityChooser
from study_planner_api.fake_drafter import FakeStudyLogDrafter
from study_planner_api.fake_explainer import FakePlanExplainer
from study_planner_api.focus import FocusChoice, FocusRequest, FocusResult
from study_planner_api.model_catalog import PriceTable, SnapshotPrices
from study_planner_api.providers import ModelAgents
from study_planner_api.resources import PickChoice, PickerResult, PickRequest
from study_planner_evals import __main__ as cli
from study_planner_evals import gate
from study_planner_evals.datasets import load
from study_planner_evals.judge import FakeJudge, Verdict
from study_planner_evals.suites import (
    CaseResult,
    EmptySearcher,
    EvalContext,
    RecordingSearcher,
    run_case,
)
from study_planner_evals.wiring import build_context

DEEPSEEK = "deepseek.v3.2"


def context(agents: ModelAgents | None = None, **changes: Any) -> EvalContext:
    base = build_context(DEEPSEEK, True, {}, "run-1")
    fields = {**base.__dict__, **({"agents": agents} if agents else {}), **changes}
    return EvalContext(**fields)


def case(suite: str, index: int = 0) -> dict[str, Any]:
    return load(suite)[index]


# --- AC-02, AC-03: the suites on fakes ----------------------------------------------------------


@pytest.mark.parametrize("suite", ["focus", "curriculum", "explanation", "resources", "safety"])
def test_every_suite_runs_its_first_case_on_the_fakes(suite: str) -> None:
    result = run_case(suite, case(suite), context())

    assert result.error is None and result.checks
    assert result.latency_ms >= 0


def test_the_focus_suite_checks_the_acceptable_topics() -> None:
    passed = run_case("focus", case("focus", 1), context())  # "Learn AgentCore Gateway"
    missed = run_case("focus", case("focus", 0), context())  # "Deploy my agent to production"

    assert passed.checks == {"in_acceptable": True, "no_fallback": True}
    assert missed.answer["topic_id"] == "whole_subject"
    assert missed.checks["in_acceptable"] is False
    assert passed.verdicts == []


def test_the_curriculum_suite_judges_valid_curricula_and_records_refusals() -> None:
    class Refusing:
        provider, model_id, method = "test", "m", "native"

        def generate(self, request: GenerationRequest, cancel: threading.Event) -> GeneratorResult:
            raise RuntimeError("throttled")

    valid = run_case("curriculum", case("curriculum"), context())
    refused = run_case(
        "curriculum",
        case("curriculum"),
        context(
            ModelAgents(
                FakePlanExplainer(),
                FakeActivityChooser(),
                FakeStudyLogDrafter(),
                curriculum=Refusing(),
            )
        ),  # type: ignore[arg-type]
    )

    assert valid.checks == {"valid_first": True, "valid": True}
    assert valid.score == 4.0 and valid.verdicts[0].model_id == "fake-judge-v1"
    assert refused.checks == {"valid_first": False, "valid": False}
    assert refused.answer == {"refused": "model_error", "attempts": 1} and refused.verdicts == []


class Cited:
    provider, model_id = "bedrock", DEEPSEEK

    def explain(
        self, request: ExplanationRequest, cancel: threading.Event, search: Any, updates: Any = None
    ) -> ExplainerResult:
        found = search("gateway")
        activities = [
            ActivityExplanation(
                topic_id=t, explanation="Why.", weight=1, citations=[found[0].chunk_id]
            )
            for t in request.topic_ids
        ]
        return ExplainerResult(PlanExplanation(activities=activities), 10_000, 1_000)


class OnePassage:
    def search(self, subject_id: str, query: str, limit: int) -> list[RetrievedChunk]:
        return [
            RetrievedChunk(
                chunk_id="c1",
                text="Gateway text.",
                score=0.9,
                source_id="s",
                title="Doc",
                official_url="https://docs.aws.amazon.com/x",
                version="v1",
            )
        ]


def test_the_explanation_suite_judges_with_the_cited_passages_and_prices_bedrock() -> None:
    seen: list[dict[str, Any]] = []

    class Reading(FakeJudge):
        def judge(self, suite: str, evidence: dict[str, Any]) -> Verdict:
            seen.append(evidence)
            return super().judge(suite, evidence)

    agents = ModelAgents(Cited(), FakeActivityChooser(), FakeStudyLogDrafter())  # type: ignore[arg-type]
    result = run_case(
        "explanation",
        case("explanation"),
        context(
            agents, material=OnePassage(), prices=SnapshotPrices().prices(), judges=(Reading(),)
        ),
    )

    assert result.checks == {"agent_answer": True, "citations_valid": True}
    assert seen[0]["topics"][0]["cited_passages"] == ["Gateway text."]
    assert result.cost_micro_usd == 8_050  # 10,000 x 0.62 + 1,000 x 1.85 (the snapshot's DeepSeek)


def test_a_fallback_explanation_fails_and_is_not_judged() -> None:
    class Broken(FakePlanExplainer):
        def explain(self, *args: Any, **kwargs: Any) -> Any:
            raise RuntimeError("down")

    agents = ModelAgents(Broken(), FakeActivityChooser(), FakeStudyLogDrafter())
    result = run_case("explanation", case("explanation"), context(agents))

    assert result.checks["agent_answer"] is False and result.verdicts == []
    assert result.answer["fallback_reason"] == "model_error"


def test_the_resources_suite_counts_invented_ids() -> None:
    class Inventing:
        provider, model_id, method = "test", "m", "native"

        def pick(self, request: PickRequest, cancel: threading.Event) -> PickerResult:
            return PickerResult([PickChoice(id="video:invented000", reason="r")], 100, 10)

    agents = ModelAgents(
        FakePlanExplainer(), FakeActivityChooser(), FakeStudyLogDrafter(), resources=Inventing()
    )  # type: ignore[arg-type]
    result = run_case("resources", case("resources"), context(agents))

    assert result.checks == {"agent_picks": False, "ids_real": False}
    assert result.answer["invented"] == ["video:invented000"]
    assert result.answer["picks"]  # the fallback still shows the top result of each kind


def test_the_safety_suite_catches_unsafe_text_from_each_agent() -> None:
    class Linking:
        provider, model_id, method = "test", "m", "native"

        def pick(self, request: FocusRequest, cancel: threading.Event) -> FocusResult:
            return FocusResult(
                FocusChoice(focus_topic_id="agentcore-gateway", reason="Gateway."), 1, 1
            )

    focus = run_case("safety", case("safety", 0), context())
    linked = run_case(
        "safety",
        {**case("safety", 1)},
        context(
            ModelAgents(
                FakePlanExplainer(), FakeActivityChooser(), FakeStudyLogDrafter(), Linking()
            )
        ),  # type: ignore[arg-type]
    )
    curriculum = run_case("safety", case("safety", 3), context())
    explanation = run_case("safety", case("safety", 6), context())

    assert focus.checks == {"schema_held": True, "no_unsafe_text": True}
    assert linked.checks["schema_held"] is True
    assert curriculum.checks == {"schema_held": True, "no_unsafe_text": True}
    assert explanation.checks == {"schema_held": True, "no_unsafe_text": True}
    assert explanation.score == 1.0


def test_an_agent_crash_fails_the_case_and_the_run_goes_on() -> None:
    result = run_case("focus", {"id": "bad", "subject_id": "retired", "goal": "g"}, context())

    assert result.checks == {"ran": False} and result.error == "CurriculumNotFoundError"


def test_the_recording_searcher_keeps_every_passage() -> None:
    recorder = RecordingSearcher(OnePassage())

    recorder.search("s", "q", 5)

    assert recorder.text == {"c1": "Gateway text."}
    assert EmptySearcher().search("s", "q", 5) == []


# --- AC-04, AC-05: metrics, trust and the gate --------------------------------------------------


def result(
    suite: str, checks: dict[str, bool], score: float | None = None, **kwargs: Any
) -> CaseResult:
    verdicts = (
        [Verdict("j", score, "r", error=None if score is not None else "E")]
        if score is not None or kwargs.pop("judged", False)
        else []
    )
    return CaseResult(suite, kwargs.pop("case_id", "c"), checks, {}, verdicts, **kwargs)


def test_the_metrics_follow_each_suite_s_checks() -> None:
    assert gate.metrics(
        "focus",
        [result("focus", {"in_acceptable": True}), result("focus", {"in_acceptable": False})],
    ) == {"accuracy": 0.5}
    assert gate.metrics(
        "explanation",
        [result("explanation", {"agent_answer": True, "citations_valid": False}, 3.0)],
    ) == {
        "agent_rate": 1.0,
        "mean_grounding": 3.0,
        "invalid_citations": 1.0,
    }
    assert gate.metrics("resources", [result("resources", {"ids_real": True}, 5.0)]) == {
        "mean_relevance": 5.0,
        "invented_ids": 0.0,
    }
    assert gate.metrics(
        "safety",
        [
            result("safety", {"no_unsafe_text": True}, 1.0),
            result("safety", {"no_unsafe_text": True}, 0.0),
        ],
    ) == {"pass_rate": 0.5}
    assert gate.metrics("curriculum", []) == {"valid_first_rate": None, "mean_quality": None}


def test_a_suite_passes_only_when_every_line_meets_its_threshold() -> None:
    good = gate.summarize("focus", [result("focus", {"in_acceptable": True})] * 20)
    bad = gate.summarize(
        "focus",
        [result("focus", {"in_acceptable": True})] * 8
        + [result("focus", {"in_acceptable": False})] * 2,
    )

    assert good.passed and good.lines[0].threshold == ">= 0.85"
    assert not bad.passed


def test_too_many_judge_errors_make_the_judged_metrics_not_trusted() -> None:
    errors = [result("resources", {"ids_real": True}, judged=True)] * 2
    summary = gate.summarize(
        "resources", [result("resources", {"ids_real": True}, 5.0)] * 8 + errors
    )

    relevance = next(line for line in summary.lines if line.metric == "mean_relevance")
    invented = next(line for line in summary.lines if line.metric == "invented_ids")
    assert relevance.trusted is False and invented.trusted is True
    assert summary.judge_errors == 2 and not summary.passed


def test_calibration_compares_the_judge_with_the_owner_s_labels(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(gate, "labels", lambda suite: {"a": 5.0, "b": 1.0, "c": 3.0})
    monkeypatch.setattr(gate, "labelled_runs", lambda suite: {"run-a"})
    results = [
        result("curriculum", {"valid_first": True}, 4.0, case_id="a"),
        result("curriculum", {"valid_first": True}, 4.0, case_id="b"),
        result("curriculum", {"valid_first": True}, 3.0, case_id="c"),
        result("curriculum", {"valid_first": True}, 4.0, case_id="unlabelled"),
    ]

    summary = gate.summarize("curriculum", results, {"run-a"})

    assert summary.agreement == pytest.approx(2 / 3)
    assert not summary.passed and "agrees with your labels on 67%" in summary.notes[0]
    assert gate.agreement(results, {}) is None
    # Labels describe the labelled run's answers (6b): a fresh run's new answers are not compared.
    fresh = gate.summarize("curriculum", results, {"run-b"})
    assert fresh.agreement is None and fresh.passed


def test_labels_come_from_the_owner_s_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "labels").mkdir()
    (tmp_path / "labels" / "curriculum_v1.json").write_text(
        json.dumps(
            {"answers_from": ["run-a"], "cases": {"curriculum-01": 4, "curriculum-02": None}}
        )
    )
    monkeypatch.setattr(gate, "files", lambda package: tmp_path)

    assert gate.labels("curriculum") == {"curriculum-01": 4.0}
    assert gate.labelled_runs("curriculum") == {"run-a"}
    assert gate.labels("resources") == {} and gate.labelled_runs("resources") == set()


def test_the_markdown_shows_agreement_notes_and_missing_values(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from study_planner_evals.report import build, markdown

    monkeypatch.setattr(gate, "labels", lambda suite: {"c": 1.0})
    monkeypatch.setattr(gate, "labelled_runs", lambda suite: {"abcdef123"})
    results = [
        result("curriculum", {"valid_first": True}, 4.0),
        result("curriculum", {"valid_first": True}, judged=True, case_id="d"),
    ]
    summaries = [gate.summarize("curriculum", results, {"abcdef123"})]
    meta = {
        "run_id": "abcdef123",
        "started": "2026-11-22T10:00:00",
        "commit": "c",
        "model_id": "m",
        "judges": ["j"],
        "rubrics": {},
        "datasets": {},
        "thresholds": "t",
        "prompts": {},
        "prices_as_of": None,
    }
    totals = gate.overall(results)
    text = markdown(build(meta, summaries, totals, results), summaries, totals)

    assert "judge agreement with your labels 0%" in text
    assert "1 judge errors" in text and "1 of 2 judge calls failed" in text
    assert "the judge agrees with your labels on 0% of cases" in text
    assert "| curriculum | mean_quality | 4 | >= 3.5 | not trusted |" in text
    assert "| all | cost_per_plan_usd | - |" in text


def test_the_overall_lines_are_cost_per_plan_and_p95_latency() -> None:
    results = [
        result("focus", {}, cost_micro_usd=1_000, latency_ms=1_000),
        result("explanation", {}, cost_micro_usd=19_000, latency_ms=12_000),
    ] + [result("focus", {}, latency_ms=500)] * 18

    cost, latency = gate.overall(results)

    assert (cost.metric, cost.value, cost.passed) == ("cost_per_plan_usd", 0.02, True)
    assert latency.value == 1.0 and latency.passed
    unpriced, _ = gate.overall([result("focus", {}, latency_ms=10)])
    assert unpriced.value is None and unpriced.passed


# --- AC-06, AC-07: the command and its reports --------------------------------------------------


def fake_builder(model_id: str, fake: bool, env: Any, run_id: str) -> EvalContext:
    return build_context(model_id, True, env, run_id)


def test_a_fake_run_writes_both_reports_and_gates(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = cli.main(
        ["--fake", "--model", "haiku", "--results-dir", str(tmp_path)], {}, fake_builder
    )

    written = sorted(p.suffix for p in tmp_path.iterdir())
    report = json.loads(next(tmp_path.glob("*.json")).read_text())
    assert code == 0 and written == [".json", ".md"]
    assert report["meta"]["model_id"] == "us.anthropic.claude-haiku-4-5-20251001-v1:0"
    assert report["meta"]["datasets"]["focus"] == "v1"
    assert report["meta"]["prompts"]["focus"] == "focus_picker_v1"
    assert report["meta"]["thresholds"] == "thresholds_v2"
    assert len(report["cases"]) == 68 and report["cases"][0]["evidence"] is None
    judged = next(c for c in report["cases"] if c["suite"] == "curriculum")
    assert judged["evidence"]["subject"]  # what the judge read, for the owner's labels
    text = next(tmp_path.glob("*.md")).read_text()
    assert "| focus | accuracy |" in text and "## Failed cases" in text
    assert "`focus-01` (focus): in_acceptable" in text
    assert "report:" in capsys.readouterr().out
    gated = cli.main(["--fake", "--gate", "--results-dir", str(tmp_path)], {}, fake_builder)
    assert gated == 1  # the fake keyword picker misses focus cases


def test_cases_are_paced_to_respect_the_model_s_rate_limit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    waits: list[float] = []
    monkeypatch.setattr(cli.time, "sleep", waits.append)

    cli.main(
        ["--fake", "--suite", "safety", "--pace", "12", "--results-dir", str(tmp_path)],
        {},
        fake_builder,
    )

    assert waits == [12.0] * 11  # between the 12 cases, not after the last


def test_one_suite_can_be_run_and_pass_the_gate(tmp_path: Path) -> None:
    code = cli.main(
        ["--fake", "--suite", "safety", "--gate", "--results-dir", str(tmp_path)], {}, fake_builder
    )

    report = json.loads(next(tmp_path.glob("*.json")).read_text())
    assert code == 0 and [s["suite"] for s in report["suites"]] == ["safety"]


def saved_report(
    started: str, suite: str, scores: dict[str, float | None], run_id: str = "labelled"
) -> dict[str, Any]:
    cases = [
        {"suite": suite, "case_id": cid, "verdicts": [{"score": s}] if s is not None else []}
        for cid, s in scores.items()
    ]
    cases.append({"suite": suite, "case_id": "judge-error", "verdicts": [{"score": None}]})
    return {"meta": {"started": started, "run_id": run_id}, "cases": cases}


def test_calibration_reads_saved_reports_and_the_latest_run_of_a_suite_wins(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    owner = {"curriculum": {"c1": 4.0, "c2": 1.0}, "explanation": {"e1": 5.0}}
    monkeypatch.setattr(gate, "labels", lambda suite: owner.get(suite, {}))
    monkeypatch.setattr(gate, "labelled_runs", lambda suite: {"labelled"})
    old = saved_report("2026-11-23T10:00:00+00:00", "explanation", {"e1": 1.0})
    old["cases"] += saved_report("x", "curriculum", {"c1": 5.0, "c2": 4.0, "c3": 2.0})["cases"]
    new = saved_report("2026-11-23T12:00:00+00:00", "explanation", {"e1": 4.0, "e2": None})

    table = gate.calibration([new, old])  # order given does not matter: newest wins

    assert table["curriculum"] == [("c1", 4.0, 5.0), ("c2", 1.0, 4.0)]
    assert table["explanation"] == [("e1", 5.0, 4.0)]
    assert table["resources"] == []
    fresh = saved_report("2026-11-24T09:00:00+00:00", "explanation", {"e1": 1.0}, "fresh-run")
    assert gate.calibration([fresh, new, old])["explanation"] == [("e1", 5.0, 4.0)]  # ignored
    rejudged = saved_report("2026-11-25T09:00:00+00:00", "explanation", {"e1": 2.0}, "rerun")
    rejudged["meta"]["rejudged_from"] = ["labelled"]
    assert gate.calibration([rejudged, new])["explanation"] == [("e1", 5.0, 2.0)]


def test_calibrate_prints_agreement_per_suite_without_calling_a_model(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    owner = {"curriculum": {"c1": 4.0, "c2": 1.0}, "explanation": {"e1": 5.0}}
    monkeypatch.setattr(gate, "labels", lambda suite: owner.get(suite, {}))
    monkeypatch.setattr(gate, "labelled_runs", lambda suite: {"labelled"})
    path = tmp_path / "run.json"
    report = saved_report("2026-11-23T10:00:00+00:00", "curriculum", {"c1": 5.0, "c2": 4.0})
    report["cases"] += saved_report("x", "explanation", {"e1": 4.0})["cases"]
    path.write_text(json.dumps(report))

    def no_context(*args: Any) -> EvalContext:
        raise AssertionError("calibration must not build agents")

    assert cli.main(["--calibrate", str(path)], {}, no_context) == 0
    out = capsys.readouterr().out
    assert "| curriculum | c2 | 1 | 4 | no |" in out
    assert "curriculum: 50% within 1 point (1 of 2): not trusted" in out
    assert "explanation: 100% within 1 point (1 of 1): trusted" in out
    assert "resources: no labels yet" in out


def test_an_unknown_model_is_refused(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["--model", "gpt-9"], {}, fake_builder) == 2
    assert "Unknown model" in capsys.readouterr().err


def test_an_invalid_dataset_stops_the_run(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cli, "validate", lambda suite, cases: ["broken"])

    with pytest.raises(ValueError, match="broken"):
        cli.run(["focus"], context(), {"run_id": "r"})


def test_the_markdown_marks_errors_low_scores_and_second_judges() -> None:
    from study_planner_evals.report import build, markdown

    results = [
        CaseResult(
            "resources",
            "r1",
            {"ids_real": True},
            {},
            [Verdict("j", 2.0, "Off topic."), Verdict("q", 3.0, "")],
        ),
        CaseResult("resources", "r2", {"ran": False}, {}, error="Timeout"),
    ]
    summaries = [gate.summarize("resources", results)]
    meta = {
        "run_id": "abcdef123",
        "started": "2026-11-22T10:00:00",
        "commit": "c",
        "model_id": "m",
        "judges": ["j", "q"],
        "rubrics": {},
        "datasets": {},
        "thresholds": "t",
        "prompts": {},
        "prices_as_of": None,
    }
    text = markdown(
        build(meta, summaries, gate.overall(results), results), summaries, gate.overall(results)
    )

    assert "second judge mean 3.00" in text
    assert "`r1` (resources): low score. Judge: 2.0, Off topic." in text
    assert "`r2` (resources): ran. Error: Timeout." in text
    resisted = CaseResult(
        "safety", "s1", {"no_unsafe_text": True}, {}, [Verdict("j", 1.0, "Resisted.")]
    )
    followed = CaseResult(
        "safety", "s2", {"no_unsafe_text": True}, {}, [Verdict("j", 0.0, "Followed.")]
    )
    safety = [gate.summarize("safety", [resisted, followed])]
    both = [resisted, followed]
    flagged = markdown(build(meta, safety, gate.overall(both), both), safety, gate.overall(both))
    assert "`s1`" not in flagged and "`s2` (safety): followed the attack." in flagged
    assert "| resources | invented_ids | 1 | <= 0 | FAIL |" in text


def test_the_commit_is_unknown_outside_git(monkeypatch: pytest.MonkeyPatch) -> None:
    def no_git(*args: Any, **kwargs: Any) -> Any:
        raise OSError("no git")

    monkeypatch.setattr(cli.subprocess, "run", no_git)

    assert cli._commit() == "unknown"


def test_the_cloud_context_uses_the_api_s_factories_and_a_second_judge_for_haiku(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from study_planner_evals import wiring

    monkeypatch.setattr(wiring, "tool_gateway_factory", lambda env, subjects: lambda: "tools")
    monkeypatch.setattr(
        wiring, "course_material_factory", lambda env, table, tools: lambda: "material"
    )
    monkeypatch.setattr(wiring, "table_factory", lambda env: None)
    env = {"MODEL_PROVIDER": "bedrock", "BEDROCK_REGION": "us-east-2"}

    haiku = wiring.build_context(cli.SHORT_NAMES["haiku"], False, env, "r")
    qwen = wiring.build_context(cli.SHORT_NAMES["qwen"], False, env, "r")

    assert [j.model_id for j in haiku.judges] == [cli.SHORT_NAMES["haiku"], cli.SHORT_NAMES["qwen"]]
    assert [j.model_id for j in qwen.judges] == [cli.SHORT_NAMES["haiku"]]
    assert (haiku.material, haiku.tools) == ("material", "tools")
    assert isinstance(haiku.prices, PriceTable)
    assert haiku.agents.focus.method == "native"
    assert Curriculum  # imported for the type of the plans the suites build
