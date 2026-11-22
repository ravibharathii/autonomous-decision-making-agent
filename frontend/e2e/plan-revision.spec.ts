import { expect, test, type Page } from "@playwright/test";

async function createPlan(page: Page, goal: string) {
  await page.getByLabel("Learning goal").fill(goal);
  await page.getByRole("button", { name: "Create study plan" }).click();
  await expect(page.locator(".plan .goal")).toHaveText(goal);
}

async function revise(page: Page, minutes: string, reason: string) {
  await page.getByRole("button", { name: "Revise this plan" }).click();
  const form = page.getByRole("form", { name: "Revise this plan" });
  await form.getByLabel("New minutes per week").fill(minutes);
  await form.getByLabel("Reason (optional)").fill(reason);
  await form.getByRole("button", { name: "Save new version" }).click();
}

test("a learner revises a plan, sees what changed, and browses the history", async ({ page }) => {
  await page.goto("/");
  await createPlan(page, "Learn plan revisions on AgentCore Runtime");
  await page.getByLabel("Progress for Agent Fundamentals").selectOption("done");
  await expect(page.getByText("1 of 5 topics done")).toBeVisible();

  await revise(page, "120", "I have less time now");

  await expect(page.getByText("Version 2 · active")).toBeVisible();
  const changes = page.getByRole("region", { name: "What changed in version 2" });
  await expect(changes.getByText("Reason: I have less time now")).toBeVisible();
  await expect(changes.getByText("Minutes per week: 300 → 120")).toBeVisible();
  await expect(changes.getByText("Kept as done: Agent Fundamentals")).toBeVisible();

  await page.reload();
  await expect(page.getByText("Version 2 · active")).toBeVisible();
  await expect(page.getByLabel("Progress for Agent Fundamentals")).toHaveValue("done");

  await page.getByRole("button", { name: "Version history" }).click();
  const versions = page.getByRole("list", { name: "Versions of this plan" });
  await expect(versions.getByRole("button")).toHaveCount(2);
  await versions.getByRole("button", { name: /Version 1/ }).click();
  await expect(page.getByText("You are viewing version 1 of 2 (read-only).")).toBeVisible();
  await expect(page.getByLabel("Progress for Agent Fundamentals")).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Revise this plan" })).toHaveCount(0);

  await page.getByRole("button", { name: "Back to the latest version" }).click();
  await expect(page.getByText("Version 2 · active")).toBeVisible();
});

test("two tabs revising the same version: the second is told to reload", async ({ context }) => {
  const first = await context.newPage();
  await first.goto("/");
  await createPlan(first, "Learn optimistic concurrency");
  const second = await context.newPage();
  await second.goto("/");
  await expect(second.locator(".plan .goal")).toHaveText("Learn optimistic concurrency");

  await revise(first, "200", "first tab");
  await expect(first.getByText("Version 2 · active")).toBeVisible();
  await revise(second, "100", "second tab, still showing version 1");

  await expect(second.getByText("This plan changed. Reload to see the latest version.")).toBeVisible();
  await second.getByRole("button", { name: "Reload" }).click();
  await expect(second.getByText("Version 2 · active")).toBeVisible();
  await expect(second.getByText("Reason: first tab")).toBeVisible();
});
