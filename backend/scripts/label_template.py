"""Slice 6a, D3: turn saved reports into a labelling sheet for the owner.

For each judged suite (curriculum, explanation, resources), the newest report that judged it
gives up to 10 cases. Writes src/study_planner_evals/labels/<suite>_v1.json (scores null, existing
scores kept) and evals/labels-to-score.md, which shows each case as the judge saw it: the
question, the agent's answer (with the cited passages for explanations) and the rubric's scale.
The judge's score is never shown.

Usage: uv run python scripts/label_template.py evals/results/<report>.json [<report>.json ...]
"""

import json
import sys
from pathlib import Path
from typing import Any

from study_planner_evals.rejudge import evidence

BACKEND = Path(__file__).resolve().parents[1]
PACKAGE = BACKEND / "src/study_planner_evals"
LABELS = PACKAGE / "labels"
GUIDE = BACKEND / "evals/labels-to-score.md"
SUITES = ("curriculum", "explanation", "resources")
PER_SUITE = 10


def scale(suite: str) -> list[str]:
    """The rubric's 1-to-5 list, as written for the judge."""
    text = (PACKAGE / "rubrics" / f"{suite}_v1.md").read_text()
    section = text.split("## Score from 1 to 5", 1)[1].strip().split("\n\n", 1)[0]
    return section.splitlines()


def quote(text: str) -> list[str]:
    return [f"> {line}" if line else ">" for line in text.splitlines()] or ["> (empty)"]


def render(suite: str, ev: dict[str, Any]) -> list[str]:
    if suite == "curriculum":
        titles = {t["topic_id"]: t["title"] for t in ev["topics"]}
        lines = [
            "**The question**",
            "",
            f"- Subject: {ev['subject']}",
            f"- Goal: {ev['learner_goal']}",
            f"- Evaluator's note (what a good answer covers): {ev['notes'] or 'none'}",
            "",
            "**The agent's topics, in order**",
            "",
        ]
        for number, topic in enumerate(ev["topics"], 1):
            needs = ", ".join(titles.get(p, p) for p in topic["prerequisites"])
            lines.append(f"{number}. {topic['title']}" + (f" (needs: {needs})" if needs else ""))
        return lines
    if suite == "resources":
        lines = [
            "**The question**",
            "",
            f"- Subject: {ev['subject']}",
            f"- Topic: {ev['topic']}",
            f"- Goal: {ev['learner_goal']}",
            "",
            "**The agent's picks**",
            "",
        ]
        for pick in ev["picks"] or []:
            lines.append(
                f"- [{pick['kind']}] {pick['title']} ({pick['source']}). Why: {pick['reason']}"
            )
        return lines if ev["picks"] else [*lines, "- (no picks)"]
    lines = [f"**The goal:** {ev['goal']}", ""]
    for topic in ev["topics"]:
        lines += [f"#### {topic['topic']}", "", "Explanation:", ""]
        lines += quote(topic["explanation"] or "(none)")
        passages = topic["cited_passages"]
        lines += ["", f"Cited passages ({len(passages)}):" if passages else "Cited passages: none"]
        for number, passage in enumerate(passages, 1):
            lines += ["", f"Passage {number}:", ""] + quote(passage)
        lines.append("")
    return lines


def main(report_paths: list[str]) -> None:
    reports = sorted(
        (json.loads(Path(p).read_text()) for p in report_paths),
        key=lambda r: r["meta"]["started"],
        reverse=True,
    )
    lines = [
        "# Cases to score (Slice 6a calibration)",
        "",
        "For each case, read the question and the agent's answer, pick the score from 1 to 5",
        "whose description fits best, and write it in",
        "`backend/src/study_planner_evals/labels/<suite>_v1.json`, for example",
        '`"curriculum-01": 4`. The judge\'s scores are deliberately not shown here.',
        "",
    ]
    LABELS.mkdir(parents=True, exist_ok=True)
    for suite in SUITES:
        judged: list[dict[str, Any]] = []
        for report in reports:
            judged = [c for c in report["cases"] if c["suite"] == suite and c["verdicts"]]
            if judged:
                break
        judged = judged[:PER_SUITE]
        path = LABELS / f"{suite}_v1.json"
        existing = json.loads(path.read_text())["cases"] if path.exists() else {}
        answers_from = [
            report["meta"]["run_id"]
            for report in reports
            if judged and judged[0] in report["cases"]
        ]
        cases = {c["case_id"]: existing.get(c["case_id"]) for c in judged}
        path.write_text(json.dumps({"answers_from": answers_from, "cases": cases}, indent=2) + "\n")
        lines += [f"## {suite} ({len(judged)} cases)", "", "**Scale (the rubric):**", ""]
        lines += scale(suite) + [""]
        for case in judged:
            lines += [f"### `{case['case_id']}`", ""]
            lines += render(suite, evidence(case))
            lines += ["", f"**Your score:** ___ (in `labels/{suite}_v1.json`)", "", "---", ""]
    GUIDE.write_text("\n".join(lines))
    print(f"wrote {GUIDE} and {LABELS}/*_v1.json")


if __name__ == "__main__":
    main(sys.argv[1:])
