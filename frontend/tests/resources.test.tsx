import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { ResourcesPanel } from "@/app/resources";
import * as api from "@/lib/api";

vi.mock("@/lib/api", async () => {
  const actual = await vi.importActual<typeof import("@/lib/api")>("@/lib/api");
  return { ...actual, findResources: vi.fn() };
});

const found: api.TopicResources = {
  topic_id: "agent-fundamentals",
  picks: [
    { kind: "video", title: "Agents explained", source: "KubeTube", url: "https://www.youtube.com/watch?v=abcdefghijk", reason: "A clear intro." },
    { kind: "book", title: "Agents in practice", source: "Ann Author, 2021", url: "https://openlibrary.org/works/OL1W", reason: "Free to borrow." },
    { kind: "article", title: "Software agent", source: "Wikipedia", url: "javascript:alert(1)", reason: "Background." },
    { kind: "course", title: "CS50 AI", source: "Harvard", url: "https://cs50.harvard.edu/ai/", reason: "A full course." }
  ],
  source: "agent",
  fallback_reason: null,
  missing: [],
  videos: "ok",
  found_at: "2026-11-22T10:00:00Z",
  model_id: "m",
  cost_usd: null
};

function panel(resources: api.TopicResources | null = null, readOnly = false) {
  return render(
    <ResourcesPanel planId="plan-1" topicId="agent-fundamentals" topic="Agent Fundamentals" resources={resources} readOnly={readOnly} />
  );
}

describe("free resources for a topic", () => {
  it("finds them on request and lists kind, link, source and reason", async () => {
    vi.mocked(api.findResources).mockResolvedValueOnce(found);
    const user = userEvent.setup();
    panel();

    await user.click(screen.getByRole("button", { name: "Find free resources for Agent Fundamentals" }));

    const list = await screen.findByRole("list", { name: "Free resources for Agent Fundamentals" });
    expect(list).toBeVisible();
    expect(api.findResources).toHaveBeenCalledWith("plan-1", "agent-fundamentals");
    const video = screen.getByRole("link", { name: "Agents explained" });
    expect(video).toHaveAttribute("href", "https://www.youtube.com/watch?v=abcdefghijk");
    expect(video).toHaveAttribute("target", "_blank");
    expect(video).toHaveAttribute("rel", "noopener noreferrer");
    expect(screen.getByText("Video")).toBeVisible();
    expect(screen.getByText("Course")).toBeVisible();
    expect(screen.getByText(/KubeTube/)).toBeVisible();
    expect(screen.getByText("A clear intro.")).toBeVisible();
    expect(screen.queryByRole("link", { name: "Software agent" })).not.toBeInTheDocument();
    expect(screen.getByText("Software agent")).toBeVisible();
    expect(screen.queryByRole("button", { name: /Find free resources/ })).not.toBeInTheDocument();
  });

  it("shows stored resources at once, with no button", () => {
    panel(found);

    expect(screen.getByRole("link", { name: "CS50 AI" })).toBeVisible();
    expect(screen.queryByRole("button")).not.toBeInTheDocument();
  });

  it("labels a fallback and explains missing kinds and resting videos", () => {
    panel({ ...found, source: "fallback", fallback_reason: "pick_error", missing: ["book", "article"], videos: "resting" });

    expect(screen.getByText("Picked automatically: the top result of each kind.")).toBeVisible();
    expect(screen.getByText("Books and articles could not be searched right now.")).toBeVisible();
    expect(screen.getByText("Video search is resting until tomorrow.")).toBeVisible();
  });

  it("says when nothing was found, and names one missing kind", () => {
    panel({ ...found, picks: [], missing: ["video"], videos: "unavailable" });

    expect(screen.getByText("No free resources were found for this topic.")).toBeVisible();
    expect(screen.getByText("Videos could not be searched right now.")).toBeVisible();
  });

  it("shows nothing on a read-only version without stored resources", () => {
    const { container } = panel(null, true);

    expect(container).toBeEmptyDOMElement();
  });

  it("shows the reason when finding fails, and lets the learner try again", async () => {
    vi.mocked(api.findResources).mockRejectedValueOnce(new Error("Free resources are unavailable right now."));
    const user = userEvent.setup();
    panel();

    await user.click(screen.getByRole("button", { name: /Find free resources/ }));

    expect(await screen.findByRole("alert")).toHaveTextContent("Free resources are unavailable right now.");
    expect(screen.getByRole("button", { name: /Find free resources/ })).toBeEnabled();
  });
});
