import { afterEach, describe, expect, it, vi } from "vitest";

import { createPlan, PlanRefusedError } from "@/lib/api";

afterEach(() => {
  vi.unstubAllGlobals();
  localStorage.clear();
});

const typed = { subject_name: "Kubernetes operators", goal: "Build one", weekly_minutes: 60, target_weeks: 2 };

describe("creating a plan for a typed subject", () => {
  it("sends the subject name", async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response("{}", { status: 201 }));
    vi.stubGlobal("fetch", fetchMock);

    await createPlan(typed);

    expect(JSON.parse(fetchMock.mock.calls[0][1].body as string)).toEqual(typed);
  });

  it("passes on the API's own refusal message", async () => {
    const detail = "We could not build a curriculum for this subject. Try rephrasing it.";
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(new Response(JSON.stringify({ detail }), { status: 422 }))
    );

    const failure = createPlan(typed);

    await expect(failure).rejects.toBeInstanceOf(PlanRefusedError);
    await expect(failure).rejects.toThrow(detail);
  });

  it("falls back to the general message for a validation list", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(new Response(JSON.stringify({ detail: [{ msg: "x" }] }), { status: 422 }))
    );

    await expect(createPlan(typed)).rejects.toThrow("Unable to create the study plan");
  });
});
