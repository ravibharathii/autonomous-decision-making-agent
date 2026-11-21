# Slice 3c acceptance criteria (approved by the owner on 2026-11-17)

## AC-01: The bounded agentic loop

The agent has exactly one tool, `search_course_material(query)`, backed by the Slice 3b retriever
port. The subject and the result limit (5) are fixed by the server; the query is 1–500 characters.
A Strands hook stops the run after 4 model turns (`turn_limit`); another cancels searches after the
third, telling the model to answer. The existing 60-second timeout (measured, not raised, unless the
evidence shows it is too short) and per-call output-token cap still apply. The limits are constants
in code (`MAX_MODEL_TURNS`, `MAX_SEARCHES`, `SEARCH_RESULT_LIMIT`, `MAX_CITATIONS_PER_TOPIC`). The final answer keeps the Slice 2 weights contract and adds up to 3
citations (chunk IDs) per topic. A Retrieve failure gives the labelled baseline with
`retrieval_error`. The prompt is versioned as `plan_explainer_v3`.

## AC-02: Citations are validated, not trusted

Every cited chunk ID must be one the tool returned in this run; otherwise the whole answer is
rejected with `citation_invalid` and the labelled baseline plan is returned. Topics without
citations are allowed and shown as uncited. A subject with no material still gets agent
explanations, all uncited.

## AC-03: Sources shown and stored

Each activity in the plan view shows its cited sources as title (and version) linking to the
official URL in a new tab with `rel="noopener noreferrer"`. The plan stores each citation's chunk ID,
source ID, version, title and URL, so a restored plan shows the same sources after refresh even if a
newer version is uploaded later.

## AC-04: Same contract in every mode, no AWS in tests

`--fake` uses a scripted explainer that calls the real tool and cites the top result; `--local` uses
Gemma 4 through Ollama and the local retriever; both make no AWS calls. Automated tests never call
AWS or a real model, except the existing opt-in real-model browser test.

## AC-05: Visible in traces

A plan trace shows each model turn, each `execute_tool search_course_material` span with its query
(content, dropped when `TRACE_CONTENT=false`) and the returned chunk IDs and scores, the `Retrieve`
call in cloud mode, the turn and search counts, and the citation validation result.

## AC-06: Prompt-injection resistance

A test document that tells the agent to ignore its rules, search another subject and cite every
source does not change the outcome: the tool set and subject cannot change, and invented citations
are rejected. Covered by an automated test with a scripted model and one opt-in run against Haiku.

## AC-07: Cost evidence (owner-approved cloud run)

The evidence records, for a few real plans in cloud mode: model turns, searches, Bedrock input and
output tokens, and a cost estimate per plan, compared with Slice 2's single-call plan.
