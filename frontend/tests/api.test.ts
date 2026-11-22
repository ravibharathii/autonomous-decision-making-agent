import { afterEach, describe, expect, it, vi } from "vitest";

import {
  createPlan,
  forgetMe,
  getPlan,
  learnerId,
  listPlans,
  listSubjects,
  recordProgress,
  sendFeedback,
  suggestNextActivity,
  type NextActivity,
  type Plan
} from "@/lib/api";

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;

const plan: Plan = {
  plan_id: "plan-1",
  correlation_id: "correlation-1",
  version: 1,
  status: "active",
  subject_id: "aws-bedrock-agentcore",
  goal: "Deploy a working AgentCore agent",
  weekly_minutes: 300,
  target_weeks: 8,
  activities: [
    { sequence: 1, topic_id: "agent-fundamentals", explanation: null, suggested_minutes: null, citations: [], progress_status: "not_started" }
  ],
  generation: null,
  created_at: "2026-11-21T10:00:00.000Z"
};

afterEach(() => {
  vi.unstubAllGlobals();
  localStorage.clear();
});

describe("study-plan API client", () => {
  it("creates and returns a plan", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify(plan), { status: 201 })
    );
    vi.stubGlobal("fetch", fetchMock);

    await expect(
      createPlan({
        subject_id: "aws-bedrock-agentcore",
        goal: "Deploy a working AgentCore agent",
        weekly_minutes: 300,
        target_weeks: 8
      })
    ).resolves.toEqual(plan);
    expect(fetchMock).toHaveBeenCalledWith(
      "http://localhost:8000/plans",
      expect.objectContaining({
        method: "POST",
        headers: { "Content-Type": "application/json", "X-Learner-Id": learnerId() }
      })
    );
  });

  it("reports a create failure", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(null, { status: 500 })));

    await expect(
      createPlan({
        subject_id: "aws-bedrock-agentcore",
        goal: "Goal",
        weekly_minutes: 60,
        target_weeks: 1
      })
    ).rejects.toThrow("Unable to create the study plan");
  });

  it("retrieves a persisted plan", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify(plan), { status: 200 })
    );
    vi.stubGlobal("fetch", fetchMock);

    await expect(getPlan("plan-1")).resolves.toEqual(plan);
    expect(fetchMock).toHaveBeenCalledWith("http://localhost:8000/plans/plan-1");
  });

  it("reports a retrieval failure", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(null, { status: 404 })));

    await expect(getPlan("missing")).rejects.toThrow("Unable to retrieve the study plan");
  });

  it("lists the configured subjects", async () => {
    const subjects = [{ subject_id: "azure-ai-foundry", display_name: "Azure AI Foundry" }];
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify(subjects), { status: 200 })
    );
    vi.stubGlobal("fetch", fetchMock);

    await expect(listSubjects()).resolves.toEqual(subjects);
    expect(fetchMock).toHaveBeenCalledWith("http://localhost:8000/subjects");
  });

  it("reports a subject listing failure", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(null, { status: 503 })));

    await expect(listSubjects()).rejects.toThrow("Unable to load the subjects");
  });

  it("creates one random learner ID per browser and reuses it", () => {
    const first = learnerId();

    expect(first).toMatch(UUID);
    expect(learnerId()).toBe(first);
    expect(localStorage.getItem("learnerId")).toBe(first);
  });

  it("replaces a stored learner ID that is not a UUID", () => {
    localStorage.setItem("learnerId", "tampered");

    expect(learnerId()).toMatch(UUID);
    expect(localStorage.getItem("learnerId")).not.toBe("tampered");
  });

  it("lists this browser's plans, following the cursor", async () => {
    const page = { plans: [], next_cursor: null };
    const fetchMock = vi
      .fn()
      .mockImplementation(async () => new Response(JSON.stringify(page), { status: 200 }));
    vi.stubGlobal("fetch", fetchMock);

    await expect(listPlans()).resolves.toEqual(page);
    await listPlans("a+b/c=");

    const headers = { headers: { "X-Learner-Id": learnerId() } };
    expect(fetchMock).toHaveBeenNthCalledWith(1, "http://localhost:8000/plans", headers);
    expect(fetchMock).toHaveBeenNthCalledWith(
      2,
      "http://localhost:8000/plans?cursor=a%2Bb%2Fc%3D",
      headers
    );
  });

  it("reports a plan listing failure", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(null, { status: 503 })));

    await expect(listPlans()).rejects.toThrow("Unable to load your plans");
  });

  it("records progress on one topic", async () => {
    const saved = { topic_id: "agent-fundamentals", status: "done", updated_at: "t" };
    const fetchMock = vi.fn().mockResolvedValue(new Response(JSON.stringify(saved), { status: 200 }));
    vi.stubGlobal("fetch", fetchMock);

    await expect(recordProgress("plan-1", "agent-fundamentals", "done")).resolves.toEqual(saved);
    expect(fetchMock).toHaveBeenCalledWith(
      "http://localhost:8000/plans/plan-1/progress/agent-fundamentals",
      {
        method: "PUT",
        headers: { "Content-Type": "application/json", "X-Learner-Id": learnerId() },
        body: JSON.stringify({ status: "done" })
      }
    );
  });

  it("reports a progress failure", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(null, { status: 404 })));

    await expect(recordProgress("plan-1", "x", "done")).rejects.toThrow(
      "Unable to save your progress"
    );
  });

  it("asks for the next activity as this learner", async () => {
    const next: NextActivity = {
      plan_complete: false,
      topic_id: "agent-fundamentals",
      title: "Agent Fundamentals",
      reason: "Start here.",
      minutes: 60,
      source: "agent",
      fallback_reason: null,
      memory_records_used: 0,
      memory_status: "ok",
      provider: "fake",
      model_id: "fake-chooser-v1",
      prompt_version: "next_activity_v1",
      latency_ms: 2,
      input_tokens: 0,
      output_tokens: 0,
      model_turns: null
    };
    const fetchMock = vi.fn().mockResolvedValue(new Response(JSON.stringify(next)));
    vi.stubGlobal("fetch", fetchMock);

    await expect(suggestNextActivity("plan-1")).resolves.toEqual(next);
    expect(fetchMock).toHaveBeenCalledWith("http://localhost:8000/plans/plan-1/next-activity", {
      method: "POST",
      headers: { "X-Learner-Id": learnerId() }
    });
  });

  it("reports a suggestion failure", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(null, { status: 500 })));

    await expect(suggestNextActivity("plan-1")).rejects.toThrow("Unable to suggest an activity");
  });

  it("sends a reaction with an optional note", async () => {
    const fetchMock = vi
      .fn()
      .mockImplementation(() => Promise.resolve(new Response(JSON.stringify({ remembered: true }))));
    vi.stubGlobal("fetch", fetchMock);

    await expect(sendFeedback("plan-1", "agent-fundamentals", "too_hard", "Too fast")).resolves.toEqual({
      remembered: true
    });
    expect(fetchMock).toHaveBeenCalledWith(
      "http://localhost:8000/plans/plan-1/next-activity/feedback",
      {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-Learner-Id": learnerId() },
        body: JSON.stringify({ topic_id: "agent-fundamentals", reaction: "too_hard", note: "Too fast" })
      }
    );
    await sendFeedback("plan-1", "agent-fundamentals", "good", "  ");
    expect(fetchMock).toHaveBeenLastCalledWith(
      "http://localhost:8000/plans/plan-1/next-activity/feedback",
      expect.objectContaining({
        body: JSON.stringify({ topic_id: "agent-fundamentals", reaction: "good" })
      })
    );
  });

  it("reports a reaction failure", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(null, { status: 404 })));

    await expect(sendFeedback("plan-1", "x", "good")).rejects.toThrow("Unable to send your reaction");
  });

  it("asks the server to forget this learner", async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response(null, { status: 204 }));
    vi.stubGlobal("fetch", fetchMock);

    await expect(forgetMe()).resolves.toBeUndefined();
    expect(fetchMock).toHaveBeenCalledWith("http://localhost:8000/learner/memory", {
      method: "DELETE",
      headers: { "X-Learner-Id": learnerId() }
    });
  });

  it("reports a forget failure", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(null, { status: 503 })));

    await expect(forgetMe()).rejects.toThrow("Unable to forget");
  });
});
