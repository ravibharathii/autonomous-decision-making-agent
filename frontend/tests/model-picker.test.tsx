import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { defaultModelId, ModelLine, ModelPicker } from "@/app/model-picker";
import * as api from "@/lib/api";

import { models } from "./modelFixtures";

vi.mock("@/lib/api", async () => {
  const actual = await vi.importActual<typeof import("@/lib/api")>("@/lib/api");
  return { ...actual, listModels: vi.fn() };
});

beforeEach(() => vi.mocked(api.listModels).mockReset());

describe("model picker", () => {
  it("lists models as the server sorted them, with cost and open weights", async () => {
    vi.mocked(api.listModels).mockResolvedValue(models);
    const onChange = vi.fn();
    const onLoaded = vi.fn();
    render(<ModelPicker value="" onChange={onChange} onLoaded={onLoaded} disabled={false} />);

    await waitFor(() => expect(onLoaded).toHaveBeenCalledWith(models));
    expect(onChange).not.toHaveBeenCalled();
    const options = screen.getAllByRole("option").map((option) => option.textContent);
    expect(options).toEqual([
      "Claude Haiku 4.5 · Anthropic · ≈ $0.0143 per plan",
      "DeepSeek v3.2 · DeepSeek · open weights · ≈ $0.0068 per plan",
      "Kimi K2.5 · Moonshot AI · open weights · price unknown"
    ]);
    expect(screen.getByText(/most expensive first · prices from AWS as of 2026-11-22/)).toBeVisible();
    expect(onLoaded).toHaveBeenCalledWith(models);
  });

  it("reports the learner's choice", async () => {
    vi.mocked(api.listModels).mockResolvedValue(models);
    const onChange = vi.fn();
    const user = userEvent.setup();
    render(
      <ModelPicker
        value={models.models[0].model_id}
        onChange={onChange}
        onLoaded={vi.fn()}
        disabled={false}
      />
    );
    await screen.findByRole("option", { name: /DeepSeek/ });

    await user.selectOptions(screen.getByLabelText("Model"), "deepseek.v3.2");

    expect(onChange).toHaveBeenLastCalledWith("deepseek.v3.2");
  });

  it("says when the choice is only recorded, not run", async () => {
    vi.mocked(api.listModels).mockResolvedValue({ ...models, runs_on: "fake", prices_as_of: null });
    render(<ModelPicker value="" onChange={vi.fn()} onLoaded={vi.fn()} disabled />);

    expect(await screen.findByText(/fake mode: the fake agents run/)).toBeVisible();
    expect(screen.getByText(/prices unavailable/)).toBeVisible();
    expect(screen.getByLabelText("Model")).toBeDisabled();
  });

  it("names a plan's model, its open weights and its cost", () => {
    const { rerender } = render(
      <ModelLine modelId="deepseek.v3.2" costUsd={0.006624} models={models} />
    );
    expect(screen.getByText("Model: DeepSeek v3.2 (open weights) · $0.0066")).toBeVisible();

    rerender(<ModelLine modelId="us.anthropic.claude-haiku-4-5-20251001-v1:0" costUsd={null} models={null} />);
    expect(screen.getByText("Model: us.anthropic.claude-haiku-4-5-20251001-v1:0")).toBeVisible();

    rerender(<ModelLine modelId="us.anthropic.claude-haiku-4-5-20251001-v1:0" costUsd={null} models={models} />);
    expect(screen.getByText("Model: Claude Haiku 4.5")).toBeVisible();

    rerender(<ModelLine modelId={null} costUsd={null} models={models} />);
    expect(screen.queryByText(/Model:/)).not.toBeInTheDocument();
  });

  it("defaults to the catalog default, or the first model when none is marked", () => {
    expect(defaultModelId(models)).toBe(models.models[0].model_id);
    const none = { ...models, models: models.models.map((model) => ({ ...model, default: false })) };
    expect(defaultModelId(none)).toBe(models.models[0].model_id);
    const later = { ...models, models: [models.models[1], { ...models.models[0] }] };
    expect(defaultModelId(later)).toBe(models.models[0].model_id);
  });
});

