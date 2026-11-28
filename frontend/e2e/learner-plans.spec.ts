import { expect, test } from "@playwright/test";

async function createPlan(page: import("@playwright/test").Page, goal: string) {
  await page.getByLabel("Learning goal").fill(goal);
  await page.getByRole("button", { name: "Create study plan" }).click();
  await expect(page.getByText(goal, { exact: true }).last()).toBeVisible();
}

test("a learner lists, reopens and records progress on their plans across refreshes", async ({
  page
}) => {
  await page.goto("/");
  await expect(page.getByText("No plans yet")).toBeVisible();

  await createPlan(page, "First goal: learn AgentCore Runtime");
  await createPlan(page, "Second goal: learn AgentCore Gateway");

  const myPlans = page.getByRole("list", { name: "My plans" });
  await expect(myPlans.getByRole("button")).toHaveCount(2);
  await expect(myPlans.getByRole("button").first()).toContainText("Second goal");

  await myPlans.getByRole("button", { name: /First goal/ }).click();
  await expect(page.locator(".plan .goal")).toHaveText("First goal: learn AgentCore Runtime");
  await expect(page.getByText("0 of 5 topics done")).toBeVisible();

  const response = page.waitForResponse(
    (r) => r.request().method() === "PUT" && r.url().includes("/progress/agent-fundamentals")
  );
  await page.getByLabel("Progress for Agent Fundamentals").selectOption("done");
  expect((await response).status()).toBe(200);
  await page.getByLabel("Progress for Strands Fundamentals").selectOption("in_progress");
  await expect(page.getByText("1 of 5 topics done")).toBeVisible();

  await page.reload();

  // The list comes from the plans-by-learner index; the open plan and its progress from the table.
  await expect(myPlans.getByRole("button")).toHaveCount(2);
  await expect(page.locator(".plan .goal")).toHaveText("First goal: learn AgentCore Runtime");
  await expect(page.getByLabel("Progress for Agent Fundamentals")).toHaveValue("done");
  await expect(page.getByLabel("Progress for Strands Fundamentals")).toHaveValue("in_progress");
  await expect(page.getByText("1 of 5 topics done")).toBeVisible();
});

test("another browser is another learner", async ({ browser }) => {
  const first = await browser.newPage();
  await first.goto("/");
  await createPlan(first, "Only in the first browser");

  const second = await (await browser.newContext()).newPage();
  await second.goto("/");

  await expect(second.getByText("No plans yet")).toBeVisible();
});
