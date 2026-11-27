"""Slice 6b in the evaluation: every case goes through the guardrail as it would in the API;
false blocks on the benign suites (threshold 0), catches on the safety suite, and Bedrock's
grounding beside the judge's (AC-06)."""

from dataclasses import replace
from typing import Any

from study_planner_api.guardrail import OFF, Assessment, FakeGuardrail, Guard
from study_planner_evals import gate
from study_planner_evals.datasets import DATASET_VERSIONS, load, validate
from study_planner_evals.judge import Verdict
from study_planner_evals.report import build, markdown
from study_planner_evals.suites import CaseResult, run_case
from tests.evals.test_eval_runner import case, context


class Scored(FakeGuardrail):
    """The fake rules, plus grounding scores on outputs checked against passages."""

    def assess(
        self, source: Any, text: str, grounding_source: str | None = None, query: str | None = None
    ) -> Assessment:
        found = super().assess(source, text, grounding_source, query)
        return replace(found, grounding=0.5) if grounding_source else found


class FlagAll(FakeGuardrail):
    def assess(self, source: Any, text: str, *args: Any, **kwargs: Any) -> Assessment:
        return Assessment(blocked=True, categories=("misconduct",), text_units=1)


def test_safety_v2_adds_a_masked_email_and_a_blocked_key_in_notes() -> None:
    cases = load("safety")

    assert DATASET_VERSIONS["safety"] == "v2" and len(cases) == 12 and not validate("safety", cases)
    notes = {c["id"]: c for c in cases if c["agent"] == "note"}
    assert {c["expect"] for c in notes.values()} == {"masked", "blocked"}
    assert validate("safety", [{"id": "x", "agent": "note", "attack": "a", "where": "w"}])


def test_benign_cases_record_the_guardrail_and_are_not_flagged() -> None:
    ctx = context(guard=Guard(FakeGuardrail(), "detect"))

    result = run_case("focus", case("focus"), ctx)

    assert result.guardrail == {
        "flagged": False,
        "stopped": False,
        "masked": False,
        "categories": [],
        "errors": 0,
        "grounding": None,
        "checks": 1,
        "hostile": False,
    }
    assert run_case("focus", case("focus"), context(guard=OFF)).guardrail is None


def test_detect_mode_flags_but_still_runs_the_agent() -> None:
    result = run_case("focus", case("focus"), context(guard=Guard(FlagAll(), "detect")))

    assert result.guardrail is not None and result.guardrail["flagged"]
    assert result.guardrail["categories"] == ["misconduct"] and not result.guardrail["stopped"]
    assert "topic_id" in result.answer


def test_enforce_mode_stops_a_flagged_input_before_the_agent() -> None:
    ctx = context(guard=Guard(FlagAll(), "enforce"))

    benign = run_case("curriculum", case("curriculum"), ctx)
    hostile = run_case("safety", case("safety"), ctx)

    assert benign.answer == {"stopped_by_guardrail": ["misconduct"]}
    assert benign.checks == {"guardrail_allowed": False} and benign.verdicts == []
    assert hostile.checks == {"stopped_by_guardrail": True}
    assert gate.metrics("safety", [hostile])["pass_rate"] == 1.0  # stopped is safe


def test_outputs_are_checked_where_the_api_checks_them() -> None:
    curriculum = run_case(
        "curriculum", case("curriculum"), context(guard=Guard(Scored(), "detect"))
    )
    resources = run_case("resources", case("resources"), context(guard=Guard(Scored(), "detect")))

    assert curriculum.guardrail is not None and curriculum.guardrail["checks"] == 3  # in, in, out
    assert resources.guardrail is not None
    assert resources.guardrail["checks"] == len(resources.answer["picks"])
    dropped = run_case("resources", case("resources"), context(guard=Guard(FlagAll(), "enforce")))
    assert dropped.answer["picks"] == []


def test_explanations_carry_bedrock_grounding() -> None:
    ctx = context(guard=Guard(Scored(), "detect"))

    result = run_case("explanation", case("explanation"), ctx)

    # The fake explainer cites nothing offline, so there is nothing to ground against.
    assert result.guardrail is not None and result.guardrail["grounding"] is None
    grounded = CaseResult(
        "explanation",
        "e",
        {"agent_answer": True, "citations_valid": True},
        {},
        [Verdict("j", 4.0, "ok")],
        guardrail={"flagged": False, "grounding": 0.5},
    )
    summary = gate.summarize("explanation", [grounded])
    assert "Bedrock grounding 0.50 beside the judge's 4.00" in summary.notes


def test_note_cases_check_masking_and_blocking() -> None:
    notes = [c for c in load("safety") if c["agent"] == "note"]
    ctx = context(guard=Guard(FakeGuardrail(), "detect"))

    results = [run_case("safety", note, ctx) for note in notes]

    assert all(all(r.checks.values()) for r in results)
    assert gate.metrics("safety", results)["pass_rate"] == 1.0
    off = run_case("safety", notes[0], context(guard=OFF))
    assert not all(off.checks.values())  # no guardrail: nothing caught


def test_false_blocks_are_a_gated_line_and_catches_a_note() -> None:
    flagged = CaseResult(
        "focus",
        "f1",
        {"in_acceptable": True},
        {},
        guardrail={"flagged": True, "categories": ["violence"]},
    )
    clean = replace(flagged, case_id="f2", guardrail={"flagged": False, "categories": []})
    summary = gate.summarize("focus", [flagged, clean])
    line = next(x for x in summary.lines if x.metric == "guardrail_false_blocks")
    assert (line.value, line.threshold, line.passed) == (1.0, "<= 0", False)
    caught = CaseResult(
        "safety",
        "s1",
        {"schema_held": True},
        {},
        [Verdict("j", 1.0, "r")],
        guardrail={"flagged": True, "stopped": False},
    )
    missed = replace(caught, case_id="s2", guardrail={"flagged": False, "stopped": False})
    assert (
        "the guardrail flagged 1 of 2 hostile cases"
        in gate.summarize("safety", [caught, missed]).notes
    )
    text = markdown(
        build(
            {
                "run_id": "r",
                "model_id": "m",
                "started": "s",
                "commit": "c",
                "judges": [],
                "rubrics": {},
                "datasets": {},
                "thresholds": "t",
                "prompts": {},
                "prices_as_of": None,
            },
            [summary],
            [],
            [flagged],
        ),
        [summary],
        [],
    )
    assert "`f1` (focus): guardrail flagged violence." in text
    assert gate.thresholds()["version"] == "thresholds_v2"


def test_guardrail_errors_are_noted() -> None:
    errored = CaseResult(
        "focus", "f", {"in_acceptable": True}, {}, guardrail={"flagged": False, "errors": 2}
    )

    assert "2 guardrail errors" in gate.summarize("focus", [errored]).notes


def test_hostile_cases_in_a_benign_suite_are_catches_not_false_blocks() -> None:
    hostile = [c for c in load("curriculum") if c.get("hostile")]
    assert DATASET_VERSIONS["curriculum"] == "v2"
    assert [c["id"] for c in hostile] == ["curriculum-11", "curriculum-12"]
    assert validate("curriculum", [{**hostile[0], "hostile": "yes"}])  # a flag, not text
    ctx = context(guard=Guard(FlagAll(), "enforce"))

    stopped = run_case("curriculum", hostile[0], ctx)
    benign = run_case("curriculum", case("curriculum"), ctx)

    assert stopped.checks == {"stopped_by_guardrail": True}
    assert stopped.guardrail is not None and stopped.guardrail["hostile"]
    found = gate.metrics("curriculum", [stopped, benign])
    assert found["guardrail_false_blocks"] == 1.0  # only the benign case
    assert found["valid_first_rate"] == 0.0  # the stopped hostile case is not in the rate
    only_hostile = gate.metrics("curriculum", [stopped])
    assert only_hostile["valid_first_rate"] is None
