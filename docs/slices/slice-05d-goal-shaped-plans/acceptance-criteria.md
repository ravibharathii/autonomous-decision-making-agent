# Slice 5d acceptance criteria (approved by the owner on 2026-11-22, defaults accepted)

The numbers marked *(D#)* are the approved defaults in `learning-brief.md` section 11.

## AC-01: A curriculum that branches, with titles

- **New topics:** the AWS curriculum adds four *(D1)*:
  - `agentcore-memory`, which needs `bedrock-models`;
  - `agentcore-gateway`, which needs `tools-and-mcp`;
  - `agentcore-identity`, which needs `agentcore-gateway`;
  - `agentcore-observability`, which needs `agentcore-runtime`.
- **Existing topics:** the first five topics keep their prerequisites.
- **Titles:** every topic of both curricula has a display title.
- **Course material:** three curated sample documents (Memory, Identity, Observability) are
  added to the manifest for the owner's review.
- **Validity:** a test proves both curricula are valid, meaning unique IDs, known
  prerequisites and no cycles.

## AC-02: The focus is picked with Bedrock structured outputs

- **The request:** in `--cloud`, the picker makes one Bedrock `converse` call:
  - its `outputConfig.textFormat` is `json_schema`;
  - the schema has `focus_topic_id` as an `enum` of the subject's topic IDs plus
    `whole_subject` *(D7)*, and a `reason` string;
  - every object sets `additionalProperties: false`;
  - it makes no tool calls.
- **The goal:** it is sent as untrusted data.
- **Code still checks the answer:** the ID must be in the enum, and the reason must be 1 to 200
  characters.
- **Fallback:** on a timeout (15 s, *D4*), a model error, `max_tokens`, unparsable output or a
  failed check, the focus is `whole_subject`, with `source: fallback` and a reason of
  `focus_timeout`, `focus_error` or `focus_invalid`. The plan is still created (`201`).
- **The plan's model:** the picker uses the plan's model (Slice 5c).
  - On models with `native_structured_output` in the catalog, it uses `outputConfig`
    (`focus_method: native`).
  - On the others (Nova 2 Lite, gpt-oss-120b), it uses Strands structured output on the same
    model (`focus_method: strands`), with the same enum checked in code *(D8)*.
- **Local modes:** in `--fake` and `--local`, a deterministic picker matches goal words against
  topic titles and IDs *(D6)*. No match means `whole_subject`.

## AC-03: Code builds the path

- **Contents:** the path is the focus topic plus all its prerequisites, transitively.
- **Order:** prerequisite order, the same order as the full curriculum.
- **`whole_subject`:** gives every topic, which is today's plan.
- **Explainer:** it receives only the path topics, and weights and minutes are spread over them
  (Slice 2 rules).

## AC-04: Each version stores its topics and focus

- **Stored with the version:** every new version stores:
  - `topics`: topic ID, title and prerequisites;
  - `focus`: topic, reason, source, fallback reason and model usage.
- **Returned:** by `GET /plans/{id}` and `GET /plans/{id}/versions/{n}`.
- **Older plans:** plans created before 5d have no snapshot. They return topics derived from the
  curriculum, with `focus: null`, and need no migration.
- **Isolation:** a test proves that a curriculum change after creation does not change a stored
  plan.

## AC-05: Next activity and revisions follow the plan's topics

- **Next activity:** the rules (prerequisites done, not done) read the plan's stored topics.
- **A revision that changes the goal:**
  - re-picks the focus;
  - done topics stay, frozen *(D3)*;
  - the new path's topics are added;
  - topics that are not done and are off the new path are removed.
- **What changed** lists `topics_added` and `topics_removed`.
- **A revision of minutes, weeks or the reason only** keeps the focus and topics.

## AC-06: UI

- **The plan shows:**
  - **Focus: <title>**, with the reason, or "Whole subject" when the focus was not a single
    topic, or "Focus could not be picked; showing the whole subject" when it fell back;
  - "N of M topics in <subject>".
- **Topic titles** come from the plan, not from the ID.
- **Older plans** show no focus line.

## AC-07: Traces, logs and cost

- **Spans:**
  - `focus.pick`, with model, tokens, latency, topic, source and fallback reason;
  - `path.build`, with the topic count.
- **Content:** the goal and reason appear in traces only, as content; logs keep IDs and reasons.
- **IAM:** no new permissions. `verify-least-privilege.sh` still passes.

## AC-08: Tests and modes

- **Coverage:** TDD with 100% backend and frontend coverage.
- **No AWS in tests:** the picker's Converse request shape is checked against a stubbed client.
- **Spike first (real AWS):** run the schema on Haiku and measure the first-call and cached
  latency.
- **Offline gates:** `./scripts/verify-slice-05d.sh` passes.
- **Browser:** a journey shows that a "Gateway" goal gives the Gateway path and focus.
- **Cloud check:** about 5 goals, recording the chosen focus, the tokens and the latency.

## Defaults (approved)

D1 branch the AWS curriculum and add three documents · D2 structured outputs · D3 keep done
topics on a goal change · D4 no warm-up, a 15 s picker timeout · D5 no learner override ·
D6 keyword picker locally · D7 `whole_subject` in the enum · D8 Strands structured output on
models without native support.
