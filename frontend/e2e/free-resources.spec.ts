import { expect, test } from "@playwright/test";

// Slice 5f: the real API finds free resources (offline fixtures and the deterministic picker in
// fake mode), stores them, and shows them again with no new search.

test("a topic gets free resources, which stay after a reload", async ({ page }) => {
  await page.goto("/");
  await page.getByLabel("Learning goal").fill("Deploy my agent to AgentCore Runtime");
  await page.getByRole("button", { name: "Create study plan" }).click();
  await expect(page.getByText("Your study plan")).toBeVisible();

  await page.getByRole("button", { name: "Find free resources for Agent Fundamentals" }).click();

  const list = page.getByRole("list", { name: "Free resources for Agent Fundamentals" });
  await expect(list.getByText("Video", { exact: true })).toBeVisible();
  await expect(list.getByText("Book", { exact: true })).toBeVisible();
  await expect(list.getByText("Article", { exact: true })).toBeVisible();
  const video = list.getByRole("link").first();
  await expect(video).toHaveAttribute("href", "https://www.youtube.com/watch?v=sample00001");
  await expect(video).toHaveAttribute("rel", "noopener noreferrer");

  await page.reload();
  await expect(page.getByRole("list", { name: "Free resources for Agent Fundamentals" })).toBeVisible();
  await expect(
    page.getByRole("button", { name: "Find free resources for Agent Fundamentals" })
  ).toHaveCount(0);
});

test("a generated plan's topics get resources too", async ({ page }) => {
  await page.goto("/");
  await page.getByLabel("Subject").selectOption("Another subject…");
  await page.getByLabel("Your subject").fill("Sourdough baking");
  await page.getByLabel("Learning goal").fill("Bake bread");
  await page.getByRole("button", { name: "Create study plan" }).click();
  await expect(page.getByText("AI-generated topics, no approved course material")).toBeVisible();

  await page
    .getByRole("button", { name: "Find free resources for Foundations of Sourdough baking" })
    .click();

  await expect(
    page.getByRole("list", { name: "Free resources for Foundations of Sourdough baking" })
  ).toBeVisible();
});
