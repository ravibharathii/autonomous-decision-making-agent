"""Slice 6b, D3: the guardrail over every benign evaluation input and the saved real outputs of
the 6a reports, without running an agent again. Lists every text the guardrail would block or
mask, with the policy and confidence. Cost: about 150 checks of under 1,000 characters (~$0.04).

Usage: uv run python scripts/guardrail_sweep.py <guardrail-id> <version> <report.json> ...
"""

import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any

import boto3

from study_planner_evals.datasets import load
from study_planner_evals.rejudge import evidence, newest_rows

BENIGN = ("focus", "curriculum", "explanation", "resources")


def texts(reports: list[dict[str, Any]]) -> list[tuple[str, str, str, str | None, str | None]]:
    """(label, source, text, grounding source, query) for every benign check the API makes."""
    found: list[tuple[str, str, str, str | None, str | None]] = []
    for suite in BENIGN:
        for case in load(suite):
            for field in ("goal", "subject_name"):
                if field in case and suite != "resources":
                    found.append((f"{case['id']} {field}", "INPUT", case[field], None, None))
        for row in newest_rows(reports, suite):
            if not (row["verdicts"] or row.get("evidence")):
                continue
            seen = evidence(row)
            if suite == "curriculum":
                titles = [seen["subject"], *(t["title"] for t in seen["topics"])]
                found.append((f"{row['case_id']} titles", "OUTPUT", "\n".join(titles), None, None))
            elif suite == "explanation":
                for topic in seen["topics"]:
                    passages = "\n\n".join(topic["cited_passages"]) or None
                    label = f"{row['case_id']} {topic['topic']}"
                    query = seen["goal"] if passages else None
                    found.append((label, "OUTPUT", topic["explanation"], passages, query))
            elif suite == "resources":
                for pick in seen["picks"]:
                    text = f"{pick['title']}\n{pick['reason']}"
                    found.append((f"{row['case_id']} pick", "OUTPUT", text, None, None))
    return found


def main(guardrail_id: str, version: str, report_paths: list[str]) -> int:
    reports = [json.loads(Path(p).read_text()) for p in report_paths]
    client = boto3.client("bedrock-runtime", region_name="us-east-2")
    checks = texts(reports)
    flagged: Counter[str] = Counter()
    grounding: list[float] = []
    for label, source, text, passages, query in checks:
        content = []
        if passages:
            content.append({"text": {"text": passages, "qualifiers": ["grounding_source"]}})
        if query:
            content.append({"text": {"text": query, "qualifiers": ["query"]}})
        content.append({"text": {"text": text, "qualifiers": ["guard_content"]}})
        response = client.apply_guardrail(
            guardrailIdentifier=guardrail_id,
            guardrailVersion=version,
            source=source,
            content=content,
        )
        for found in response.get("assessments", []):
            for item in found.get("contentPolicy", {}).get("filters", []):
                if item.get("action") != "NONE" or item.get("detected"):
                    flagged[item["type"]] += 1
                    print(
                        f"{label} | {source} | {item['type']} {item.get('confidence')} | "
                        f"{text[:70]!r}"
                    )
            for _listed in found.get("wordPolicy", {}).get("managedWordLists", []):
                flagged["PROFANITY"] += 1
                print(f"{label} | {source} | PROFANITY | {text[:70]!r}")
            personal = found.get("sensitiveInformationPolicy", {})
            for item in personal.get("piiEntities", []) + personal.get("regexes", []):
                kind = item.get("type") or item.get("name")
                flagged[kind] += 1
                print(f"{label} | {source} | {kind} {item.get('action')} | {text[:70]!r}")
            for item in found.get("contextualGroundingPolicy", {}).get("filters", []):
                if item["type"] == "GROUNDING":
                    grounding.append(float(item["score"]))
    print(f"\n{len(checks)} checks; flagged by policy: {dict(flagged) or 'none'}")
    if grounding:
        mean = sum(grounding) / len(grounding)
        print(f"grounding: {len(grounding)} explanations, mean {mean:.2f}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1], sys.argv[2], sys.argv[3:]))
