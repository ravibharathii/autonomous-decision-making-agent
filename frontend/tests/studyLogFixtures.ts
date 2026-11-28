import type { StudyLog } from "@/lib/api";

export const draft: StudyLog = {
  log_id: "log-1",
  plan_id: "plan-1",
  repository: "o/study-log-sandbox",
  status: "awaiting_approval",
  title: "Week 1: Agent Fundamentals done",
  body: "Done.\n\n---\nstudy-log-id: log-1",
  content_sha256: "a".repeat(64),
  source: "agent",
  fallback_reason: null,
  provider: "fake",
  model_id: "fake-drafter-v1",
  prompt_version: "study_log_v1",
  created_at: "2026-11-22T09:00:00.000Z",
  expires_at: "2026-11-23T09:00:00.000Z",
  sending_at: null,
  issue_number: null,
  issue_url: null,
  failure_reason: null,
  retryable: false,
  events: [
    {
      sequence: 1,
      type: "drafted",
      at: "2026-11-22T09:00:00.000Z",
      actor: "agent",
      content_sha256: "a".repeat(64),
      github_status: null,
      issue_number: null,
      reason: null
    }
  ]
};
