import { expect, test as setup } from "@playwright/test";
import { DEMO_STATE, PASSWORD } from "./helpers";

setup("a visitor signs up and opens the demo project", async ({ page }) => {
  setup.setTimeout(180_000);
  await page.goto("/signup");
  await page.getByLabel("Name").fill("Demo Owner");
  await page.getByLabel("Email").fill("owner@example.com");
  await page.getByLabel("Password").fill(PASSWORD);
  await page.getByRole("button", { name: "Create account" }).click();
  await page.getByRole("button", { name: /Look around first/ }).click();
  await page.waitForURL("**/overview", { timeout: 150_000 });
  await expect(page.getByText("Synthetic").first()).toBeVisible();
  await page.context().storageState({ path: DEMO_STATE });
});
