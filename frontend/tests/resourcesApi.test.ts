import { afterEach, describe, expect, it, vi } from "vitest";

import { findResources, learnerId } from "@/lib/api";

afterEach(() => {
  vi.unstubAllGlobals();
  localStorage.clear();
});

const found = {
  topic_id: "agent-fundamentals",
  picks: [],
  source: "agent",
  fallback_reason: null,
  missing: [],
  videos: "ok",
  found_at: "2026-11-22T10:00:00Z",
  model_id: "m",
  cost_usd: null
};

describe("finding free resources", () => {
  it("posts to the topic's resources as the learner", async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response(JSON.stringify(found), { status: 200 }));
    vi.stubGlobal("fetch", fetchMock);

    await expect(findResources("plan-1", "agent-fundamentals")).resolves.toEqual(found);
    expect(fetchMock).toHaveBeenCalledWith(
      "http://localhost:8000/plans/plan-1/topics/agent-fundamentals/resources",
      { method: "POST", headers: { "X-Learner-Id": learnerId() } }
    );
  });

  it("passes on the API's message, or a general one", async () => {
    const detail = "Free resources are unavailable right now.";
    vi.stubGlobal(
      "fetch",
      vi
        .fn()
        .mockResolvedValueOnce(new Response(JSON.stringify({ detail }), { status: 503 }))
        .mockResolvedValueOnce(new Response("oops", { status: 500 }))
        .mockResolvedValueOnce(new Response(JSON.stringify({ detail: [{ msg: "x" }] }), { status: 422 }))
    );

    await expect(findResources("p", "t")).rejects.toThrow(detail);
    await expect(findResources("p", "t")).rejects.toThrow("Free resources could not be found.");
    await expect(findResources("p", "t")).rejects.toThrow("Free resources could not be found.");
  });
});
