import { render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { ModelPicker } from "@/app/model-picker";
import * as api from "@/lib/api";

// Its own file, with no beforeEach mockReset: in this Vitest version, a mock reset and then
// rejected is reported as a test failure even though the component handles the rejection.
vi.mock("@/lib/api", async () => {
  const actual = await vi.importActual<typeof import("@/lib/api")>("@/lib/api");
  return { ...actual, listModels: vi.fn() };
});

describe("model picker without models", () => {
  it("falls back to the server's default when models cannot load", async () => {
    vi.mocked(api.listModels).mockRejectedValue(new Error("down"));
    render(<ModelPicker value="" onChange={vi.fn()} onLoaded={vi.fn()} disabled={false} />);

    await waitFor(() =>
      expect(screen.getByText(/Models could not be loaded; the default model will be used/)).toBeVisible()
    );
    expect(screen.queryByLabelText("Model")).not.toBeInTheDocument();
  });

});
