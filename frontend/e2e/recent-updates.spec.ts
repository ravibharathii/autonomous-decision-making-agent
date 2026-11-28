import { expect, test } from "@playwright/test";

test("a new plan shows a recent AWS update on the topic the agent attached it to", async ({
  page
}) => {
  await page.goto("/");
  await page.getByLabel("Learning goal").fill("Build an agent with memory");
  await page.getByRole("button", { name: "Create study plan" }).click();
  await expect(page.locator(".plan .goal")).toHaveText("Build an agent with memory");

  // --fake: the same tool code as the Lambda, over an offline sample of the What's New feed.
  const updates = page.getByRole("list", { name: "Recent AWS updates for Agent Fundamentals" });
  const link = updates.getByRole("link").first();
  await expect(link).toBeVisible();
  await expect(link).toHaveAttribute("href", /^https:\/\/aws\.amazon\.com\/about-aws\/whats-new\/sample\//);

  await page.reload();
  await expect(updates.getByRole("link")).toHaveCount(1);
});
