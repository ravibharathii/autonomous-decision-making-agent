import { expect, test } from "@playwright/test";

// Opt-in: runs only with E2E_REAL_MODEL=1 and MODEL_PROVIDER=ollama|bedrock (costs time or money).
test.skip(process.env.E2E_REAL_MODEL !== "1", "set E2E_REAL_MODEL=1 to call a real model");

test("a real model explains, time-boxes, and persists the plan", async ({ page }) => {
  test.setTimeout(240_000);
  const weeklyMinutes = 240;
  const targetWeeks = 6;

  await page.goto("/");
  await page.getByLabel("Learning goal").fill("Build and deploy a production-ready AgentCore agent");
  await page.getByLabel("Minutes per week").fill(String(weeklyMinutes));
  await page.getByLabel("Target weeks").fill(String(targetWeeks));
  await page.getByRole("button", { name: "Create study plan" }).click();

  const label = page.getByText(/^Explained by (ollama|bedrock) · /);
  const fallback = page.getByText("Baseline plan — agent unavailable");
  await expect(label.or(fallback)).toBeVisible({ timeout: 200_000 });
  await expect(fallback, "agent fell back: check fallback_reason in the API log").toHaveCount(0);
  await expect(label).toBeVisible();
  await expect(page.locator(".plan .explanation")).toHaveCount(5);
  for (const text of await page.locator(".plan .explanation").allTextContents()) {
    expect(text.trim().length).toBeGreaterThan(0);
  }
  const minutes = (await page.locator(".plan .minutes").allTextContents()).map((text) =>
    Number.parseInt(text, 10)
  );
  expect(minutes).toHaveLength(5);
  expect(minutes.every((value) => value > 0)).toBe(true);
  expect(minutes.reduce((total, value) => total + value, 0)).toBeLessThanOrEqual(
    weeklyMinutes * targetWeeks
  );
  const explanations = await page.locator(".plan .explanation").allTextContents();

  await page.reload();

  await expect(label).toBeVisible();
  await expect(page.locator(".plan .explanation")).toHaveText(explanations);
});
