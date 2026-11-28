# Slice 7b implementation evidence

## Step 0: the history is safe to publish (AC-01), 2026-11-27

- **gitleaks 8.30.1, `gitleaks git --redact .`:** 21 commits, about 7.9 MB scanned, 7 findings
  on 4 lines, all deliberate fake keys in tests:
  - `backend/tests/unit/test_telemetry.py:31` (`AKIA…`, 3 commits) and `:107` (`ghp_…`, 2 commits):
    the trace sanitizer removes keys;
  - `backend/tests/unit/test_guardrail.py:270` and `backend/tests/contract/test_guardrails_api.py:159`
    (`AKIA…`): the guardrail blocks a key in learner text.
- **Owner review:** the owner confirmed all 7 are fake and approved `.gitleaksignore`, which lists
  those exact fingerprints (commit, file, rule, line), so any new finding still fails.
- **Re-scan with `.gitleaksignore`:** `no leaks found`.
- **Other identifiers, every added line of the history:**
  - 12-digit numbers: only placeholders (`111111111111`, `123456789012`, `000000000001`,
    `555555555555`), a timestamp, and `753240598075` (AWS's public account for the Lambda Web
    Adapter layer). The owner's account ID: absent.
  - emails: only invented ones (`owner@study-planner.local`, `@example.com`, `a@b.co`). The
    owner's email: absent.
  - ARNs with an account ID: none.
  - the owner's GitHub username and the private sandbox repo name: 10 lines in the 5b
    documents.
