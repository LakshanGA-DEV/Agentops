import { expect, test, type Page } from "@playwright/test";
import { call, DEMO_STATE, newProject, watch } from "./helpers";

let problems: string[] = [];
test.beforeEach(({ page }) => { problems = watch(page); });
test.afterEach(() => { expect(problems).toEqual([]); });

type Run = { id: string; number: number; case_key: string; outcome: string };
async function project(page: Page): Promise<string> {
  const { workspaces } = await call<{ workspaces: { projects: { id: string }[] }[] }>(page, "GET", "/auth/me");
  return `/projects/${workspaces[0]!.projects[0]!.id}`;
}

test.describe("in the demo project", () => {
  test.use({ storageState: DEMO_STATE });

  test("the accuracy page shows what was measured and reads any text", async ({ page }) => {
    await page.goto("/accuracy");
    for (const name of ["Secrets and personal data", "Unsupported figures", "Refusals", "Failure types", "Comparing agents"]) await expect(page.getByRole("heading", { name, exact: true })).toBeVisible();
    await expect(page.getByRole("cell", { name: "Recall" }).first()).toBeVisible();
    await page.getByRole("button", { name: "Read it" }).click();
    await expect(page.getByTestId("reader-result")).toHaveText("3 hidden");
    await expect(page.getByText("DB_PASSWORD=[REDACTED", { exact: false })).toBeVisible();
    await page.getByLabel("What should be read").selectOption("figures");
    await page.getByRole("button", { name: "Read it" }).click();
    await expect(page.locator("mark")).toHaveText(["3"]); // 24.90 and 6 PM are in the tool result, written differently
  });

  test("the quality gate separates a pass, a fail and too little evidence", async ({ page }) => {
    const base = await (async () => { await page.goto("/benchmarks"); return project(page); })();
    const all = await call<{ id: string; labels: string[] }[]>(page, "GET", `${base}/benchmarks`);
    const id = all.sort((a, b) => b.labels.length - a.labels.length)[0]!.id;
    await page.goto(`/benchmarks/${id}?tab=gate`);
    const limit = page.getByLabel("Success rate, at least (%)");
    const check = page.getByRole("button", { name: "Check", exact: true });
    await limit.fill("20");
    await check.click();
    await expect(page.getByText("Every configuration was checked against your limits.")).toBeVisible();
    await limit.fill("100");
    await check.click();
    await expect(page.getByText("Did not pass", { exact: true }).first()).toBeVisible();
    await expect(page.getByText(`python -m agentops_sdk gate ${id} --min-success 1`)).toBeVisible();
  });

  test("two runs side by side, then the failed one becomes a test case", async ({ page }) => {
    await page.goto("/traces");
    const base = await project(page);
    const runs = (await call<{ items: Run[] }>(page, "GET", `${base}/runs?limit=200`)).items.filter((r) => r.case_key);
    const bad = runs.find((r) => r.outcome === "fail" && runs.some((g) => g.outcome === "pass" && g.case_key === r.case_key))!;
    const good = runs.find((r) => r.outcome === "pass" && r.case_key === bad.case_key)!;
    await page.goto(`/traces/compare?a=${good.id}&b=${bad.id}`);
    await expect(page.getByRole("columnheader", { name: `B: #${bad.number}` })).toBeVisible();
    await expect(page.getByRole("heading", { name: "Step by step" })).toBeVisible();
    await page.getByRole("button", { name: "Swap" }).click();
    await expect(page.getByRole("columnheader", { name: `A: #${bad.number}` })).toBeVisible();

    const mine = await call<{ id: string }>(page, "POST", `${base}/datasets`, { name: "Mistakes we made", description: "", cases: [{ key: "one", input: "What is 1 + 1?", expected: 2, category: "arithmetic" }] });
    await page.goto(`/traces/${bad.id}`);
    await page.getByRole("button", { name: "Save as test case" }).click();
    const dialog = page.getByRole("dialog");
    await expect(dialog.getByLabel("The right answer")).toHaveValue(""); // a wrong answer is never offered as the truth
    await dialog.getByLabel("Dataset").selectOption(mine.id);
    await dialog.getByLabel("The right answer").fill("The right answer, written by a person.");
    await dialog.getByRole("button", { name: "Save" }).click();
    await page.waitForURL(`**/datasets/${mine.id}`);
    await expect(page.getByText("The right answer, written by a person.").first()).toBeVisible();
  });

  test("the guide and the search find pages by their words", async ({ page }) => {
    await page.goto("/guide");
    await page.getByPlaceholder(/Search the guide/).fill("P95");
    await expect(page.getByRole("term").filter({ hasText: "P95" })).toBeVisible();
    await page.getByPlaceholder(/Search the guide/).fill("zzzz");
    await expect(page.getByText("Nothing matches")).toBeVisible();
    await page.keyboard.press("Control+k");
    await page.getByRole("dialog").getByRole("combobox").fill("compare two");
    await page.keyboard.press("Enter");
    await page.waitForURL("**/traces/compare");
  });
});

test("a new project shows its first steps until they are done or hidden", async ({ page }) => {
  await newProject(page);
  await page.goto("/overview");
  await expect(page.getByRole("heading", { name: "First steps" })).toBeVisible();
  await expect(page.getByRole("link", { name: /Create an agent$/ }).first()).toBeVisible();
  await page.getByRole("button", { name: "Hide" }).click();
  await expect(page.getByRole("heading", { name: "First steps" })).toHaveCount(0);
  await page.reload();
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  await expect(page.getByRole("heading", { name: "First steps" })).toHaveCount(0);
});
