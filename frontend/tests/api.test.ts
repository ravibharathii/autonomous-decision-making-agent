import { afterEach, describe, expect, it, vi } from "vitest";

import { createPlan, getPlan, listSubjects, type Plan } from "@/lib/api";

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
    { sequence: 1, topic_id: "agent-fundamentals", explanation: null, suggested_minutes: null, citations: [] }
  ],
  generation: null
};

afterEach(() => vi.unstubAllGlobals());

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
      expect.objectContaining({ method: "POST" })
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
});
