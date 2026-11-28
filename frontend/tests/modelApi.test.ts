import { afterEach, describe, expect, it, vi } from "vitest";

import { listModels } from "@/lib/api";

import { models } from "./modelFixtures";

afterEach(() => vi.unstubAllGlobals());

describe("model list API client", () => {
  it("loads the curated models", async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response(JSON.stringify(models)));
    vi.stubGlobal("fetch", fetchMock);

    await expect(listModels()).resolves.toEqual(models);
    expect(fetchMock).toHaveBeenCalledWith("http://localhost:8000/models");
  });

  it("reports a failure", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response("", { status: 500 })));

    await expect(listModels()).rejects.toThrow("Unable to load the models");
  });
});
