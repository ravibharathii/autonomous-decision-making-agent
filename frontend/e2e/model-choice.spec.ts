import { expect, test } from "@playwright/test";

// Slice 5c: the real API serves the catalog with the dated price snapshot; the fake agents run.

test("a learner picks an open-weight model and the plan names it", async ({ page }) => {
  await page.goto("/");
  const picker = page.getByLabel("Model");
  await expect(picker.locator("option").first()).toHaveText(
    "Claude Haiku 4.5 · Anthropic · ≈ $0.0143 per plan"
  );
  await expect(picker.locator("option")).toHaveCount(7);
  await expect(picker.locator("option").last()).toHaveText(/^gpt-oss-120b · OpenAI · open weights/);
  await expect(page.getByText(/most expensive first · prices from AWS as of 2026-11-22/)).toBeVisible();
  await expect(page.getByText(/fake mode: the fake agents run/)).toBeVisible();

  await picker.selectOption({ label: "DeepSeek v3.2 · DeepSeek · open weights · ≈ $0.0068 per plan" });
  await page.getByLabel("Learning goal").fill("Compare models on one plan");
  await page.getByRole("button", { name: "Create study plan" }).click();

  await expect(page.locator(".plan .goal")).toHaveText("Compare models on one plan");
  await expect(page.getByText("Model: DeepSeek v3.2 (open weights)")).toBeVisible();
});
