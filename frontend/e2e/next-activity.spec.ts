import { expect, test, type Page } from "@playwright/test";

async function createPlan(page: Page, goal: string) {
  await page.getByLabel("Learning goal").fill(goal);
  await page.getByRole("button", { name: "Create study plan" }).click();
  await expect(page.locator(".plan .goal")).toHaveText(goal);
}

async function askForNext(page: Page) {
  await page.getByRole("button", { name: "What should I study next?" }).click();
  const card = page.getByRole("region", { name: "Suggested next activity" });
  await expect(card).toBeVisible();
  return card;
}

test("a learner gets a next activity, reacts, is remembered, and can be forgotten", async ({
  page
}) => {
  await page.goto("/");
  await createPlan(page, "Learn AgentCore Memory");
  await page.getByLabel("Progress for Agent Fundamentals").selectOption("done");
  await expect(page.getByText("1 of 4 topics done")).toBeVisible();  // Slice 5d: the Memory path

  let card = await askForNext(page);
  await expect(card.getByRole("button", { name: "Strands Fundamentals" })).toBeVisible();
  await expect(card.getByText(/prerequisites are done/)).toBeVisible();
  await expect(card.getByText(/remembered about you/)).toHaveCount(0);

  await card.getByLabel("Note (optional)").fill("I prefer short hands-on labs");
  await card.getByRole("button", { name: "Too hard" }).click();
  await expect(card.getByText("Thanks, I'll remember that.")).toBeVisible();

  card = await askForNext(page);
  await expect(card.getByText("Using 1 things remembered about you")).toBeVisible();
  await expect(card.getByText(/I prefer short hands-on labs/)).toBeVisible();

  await page.getByRole("button", { name: "Forget what you know about me" }).click();
  await page.getByRole("button", { name: "Yes, forget" }).click();
  await expect(page.getByText("Done: what the agent remembered about you is erased.")).toBeVisible();

  card = await askForNext(page);
  await expect(card.getByText(/remembered about you/)).toHaveCount(0);
});

test("a choice that breaks the rules is replaced by the next topic in plan order", async ({
  page
}) => {
  await page.goto("/");
  await createPlan(page, "Rush ahead #break-rules");

  const card = await askForNext(page);

  await expect(card.getByRole("button", { name: "Agent Fundamentals" })).toBeVisible();
  await expect(
    card.getByText("Next in plan order: the agent's choice could not be used.")
  ).toBeVisible();
});
