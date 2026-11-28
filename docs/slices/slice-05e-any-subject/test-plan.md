# Slice 5e test plan

Work is test-first, with 100% backend and frontend coverage. No test calls AWS.

| Layer | What it proves | AC |
| --- | --- | --- |
| Domain: input | Subject rules (2 to 80 characters, the allowed characters, at least one letter or digit); a curated display name matches whatever the case | AC-01 |
| Domain: checks | Each rule gives an exact error: too few or too many topics, a bad or duplicate ID, a bad or unsafe title, too many prerequisites, an unknown prerequisite, a self prerequisite, a cycle, no starting topic; a valid proposal gives none | AC-03 |
| Domain: generation | Valid on attempt 1; invalid, then valid on attempt 2, with the errors and the first proposal in the second request; invalid twice, so `invalid`; a model error and a timeout fail with no retry; an answer not in the schema counts as an invalid attempt; the span holds attempts and errors as content | AC-02, AC-03, AC-07 |
| Domain: generators | Schema (`additionalProperties: false` everywhere, the ID pattern); the native request shape (`outputConfig`, the subject as data); `max_tokens` and junk; the Strands generator; the deterministic generator and its `#bad-curriculum` and `#no-curriculum` markers | AC-02, AC-08 |
| Domain: explainer without tools | No search and no updates: the Strands agent gets no tools and the no-tools prompt; the fake writes no citations; the prompt version is recorded | AC-04 |
| Domain: `curriculum_for` | Curated plans read the curated curriculum; generated plans read their own | AC-05 |
| Unit: providers | Native or Strands generator per catalog flag; deterministic for fake and Ollama | AC-02 |
| Integration (DynamoDB Local) | `META.curriculum` round-trips and is returned with every version; curated plans have none | AC-04 |
| Contract | `subject_name` or `subject_id`, not both or neither; the rules give `422` with no model call; a curated name uses the curated path; a generated plan: subject ID, label data, no citations, no updates, the focus over generated topics; the retry; a failure gives `422` and stores nothing; revisions move the path through the stored topics with no generation call; a revision naming a subject gives `422`; next activity and study log read the stored topics; the cost includes generation tokens; logs never hold the subject | AC-01 to AC-07 |
| Frontend | "Another subject…" shows the text field with client-side limits; `subject_name` is sent; the generated label and the generation line; no Sources; a `422` message keeps the inputs; the plan list names generated subjects | AC-06 |
| Browser | A typed subject gives a labelled plan; `#bad-curriculum` still gives one, in 2 attempts | AC-08 |
| Cloud, opt-in | `cloud-curriculum-check.sh`: about 8 plans across 4 models and 4 subjects, recording attempts, errors, focus and cost | AC-08 |

## Known limitation

The plan list index projects five attributes (`plan_id`, `subject_id`, `goal`, `status`,
`created_at`). Adding `subject_name` to an `INCLUDE` projection means recreating the index in
AWS, so the list shows generated plans as "AI-generated subject" with their goal. The plan page
shows the subject name.
