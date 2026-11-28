# Slice 5d test plan

Work is test-first, with 100% backend and frontend coverage. No test calls AWS.

| Layer | What it proves | AC |
| --- | --- | --- |
| Domain: path | Branches; the first five topics are unchanged; titles; focus plus prerequisites in order; the whole subject; an unknown focus; snapshots | AC-01, AC-03 |
| Domain: focus | The enum schema (`additionalProperties: false`); a valid pick; invalid IDs and reasons, errors and timeouts fall back; the keyword picker; the native request shape; `max_tokens` and junk; the Strands picker | AC-02 |
| Domain: revision | A new focus keeps done topics, adds the new path, drops the rest; without a focus, everything is kept; nothing left | AC-05 |
| Unit: providers | Native or Strands per catalog flag; keyword for fake and Ollama; one runtime client per region | AC-02 |
| Integration | Topics, focus and topics added and removed round-trip per version; older plans have no snapshot | AC-04 |
| Contract | The Gateway goal gives the Gateway path; a broad goal; a failing picker; a revision that moves the path; minutes-only revisions; next activity on the path; older and retired-subject plans; untrusted goal | AC-02 to AC-07 |
| Frontend | The focus line (focus, whole subject, fallback, none); plan titles; topics added and removed | AC-06 |
| Browser | Gateway goal, then a Memory goal by revision | AC-08 |
| Cloud, opt-in | `cloud-goal-check.sh`: 11 plans across goals and models, native and Strands | AC-08 |
