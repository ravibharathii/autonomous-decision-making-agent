import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import Page from "@/app/page";
import * as api from "@/lib/api";

import { models } from "./modelFixtures";

// Its own file, with no mock reset: see model-picker-failure.test.tsx.
vi.mock("@/lib/api", async () => {
  const actual = await vi.importActual<typeof import("@/lib/api")>("@/lib/api");
  return {
    ...actual,
    createPlan: vi.fn(),
    listSubjects: vi.fn(),
    listPlans: vi.fn(),
    listModels: vi.fn()
  };
});

describe("a refused subject", () => {
  it("shows the API's message and keeps what the learner typed", async () => {
    const detail = "We could not build a curriculum for this subject. Try rephrasing it.";
    vi.mocked(api.listSubjects).mockResolvedValue([]);
    vi.mocked(api.listPlans).mockResolvedValue({ plans: [], next_cursor: null });
    vi.mocked(api.listModels).mockResolvedValue(models);
    vi.mocked(api.createPlan).mockRejectedValue(new api.PlanRefusedError(detail));
    const user = userEvent.setup();
    render(<Page />);
    await user.selectOptions(await screen.findByLabelText("Subject"), "Another subject…");
    await user.type(screen.getByLabelText("Your subject"), "Underwater basket weaving");

    await user.click(screen.getByRole("button", { name: "Create study plan" }));

    expect(await screen.findByText(detail)).toBeVisible();
    expect(screen.getByLabelText("Your subject")).toHaveValue("Underwater basket weaving");
  });
});
