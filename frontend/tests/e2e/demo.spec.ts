import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";
import { call, DEMO_STATE, downloaded, fakeProvider, newProject, watch } from "./helpers";

test.use({ storageState: DEMO_STATE });
let problems: string[] = [];
test.beforeEach(({ page }) => { problems = watch(page); });
test.afterEach(() => { expect(problems).toEqual([]); });

test("C. failure investigation: from the overview to the failed step", async ({ page }) => {
  await page.goto("/overview");
  await page.getByRole("link", { name: /fail/i }).first().click();
  await page.waitForURL(/traces/);
  if (/traces(\?|$)/.test(page.url())) await page.getByRole("table").getByRole("link").first().click();
  await expect(page.getByRole("heading", { level: 1 })).toContainText("Run #");
  await page.getByLabel("Errors only").check().catch(() => undefined);
  await expect(page.getByLabel("Selected step")).toBeVisible();
});

test("a person approves one action and the run continues", async ({ page }) => {
  await page.goto("/approvals");
  await page.getByRole("table").getByRole("button", { name: /Send email/ }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("Note").fill("Checked with the customer.");
  await dialog.getByRole("button", { name: "Approve" }).click();
  await page.getByRole("tab", { name: /Approved/ }).click();
  await expect(page.getByRole("table").getByText("Send email")).toBeVisible();
  const { workspaces } = await call<{ workspaces: { projects: { id: string }[] }[] }>(page, "GET", "/auth/me");
  const pid = workspaces[0]!.projects[0]!.id;
  await expect.poll(async () => (await call<{ items: { status: string }[] }>(page, "GET", `/projects/${pid}/runs?status=awaiting_approval`)).items.length).toBe(1);
});

test("the Model Lab: register, connect, choose, estimate, run, inspect, compare, export", async ({ page }) => {
  await page.goto("/lab/models/new");
  await page.getByLabel("Name", { exact: true }).fill("Comet, second set-up");
  await page.getByLabel("Provider", { exact: true }).selectOption("synthetic");
  await page.getByLabel("Model ID").fill("sim-comet");
  await page.getByRole("button", { name: "Register model" }).click();
  await page.waitForURL(/lab\/models\/[0-9a-f]{32}$/);
  await page.getByRole("button", { name: "Test connection" }).click();
  await expect(page.getByRole("status").filter({ hasText: /\w/ }).or(page.getByText(/simulator|ready|connected/i)).first()).toBeVisible();
  // The benchmark's own record, integrity checks and thresholds
  await page.goto("/lab/benchmarks");
  await page.getByRole("link", { name: /Reasoning Core/ }).click();
  await page.getByRole("tab", { name: "Integrity" }).click();
  await expect(page.getByText("Contradictory references")).toBeVisible();
  await page.getByRole("tab", { name: "What the model sees" }).click();
  await expect(page.getByText(/Reference:/).first()).toBeVisible();
  await page.getByRole("link", { name: "Evaluate" }).click();
  await page.getByRole("checkbox", { name: /Comet, second set-up/ }).check();
  await page.getByRole("checkbox", { name: /Sim Ember/ }).check();
  await page.getByLabel("Trials per question").fill("3");
  await expect(page.getByRole("button", { name: /^Start/ })).toHaveCount(0); // no start without an estimate
  await page.getByRole("button", { name: "Estimate" }).click();
  await expect(page.getByText("up to 288 with retries").first()).toBeVisible();
  await page.getByRole("button", { name: "Start 2 evaluations" }).click();
  await page.waitForURL("**/lab/history");
  const mine = page.getByRole("row").filter({ hasText: "Comet, second set-up" }).first();
  await expect(mine.getByText("Completed")).toBeVisible({ timeout: 60_000 });
  await mine.getByRole("link").click();
  await expect(page.getByText("Expected and actual")).toBeVisible();
  await expect(page.getByText(/at least 80/)).toBeVisible();
  // Wrong answers next to their reference
  await page.getByRole("tab", { name: "Errors" }).click();
  await page.getByRole("button", { name: "Read them" }).first().click();
  await page.getByRole("table").getByRole("button").first().click();
  await expect(page.getByRole("dialog").getByText(/^Reference/)).toBeVisible();
  await page.keyboard.press("Escape");
  const report = await downloaded(page, page.getByRole("button", { name: "Report" }));
  expect(report.text).toContain("Reasoning Core");
  expect(report.text.toLowerCase()).toContain("synthetic");
  // Compare with another model under the same protocol
  await page.goto("/lab/compare");
  await page.getByRole("button", { name: /Reasoning Core.*models/ }).first().click();
  await expect(page.getByRole("heading", { name: "Side by side" })).toBeVisible();
  await expect(page.getByText(/adjusted for the number of pairs/).first()).toBeVisible();
});

test("a model with no known price is never evaluated without a clear yes", async ({ page }) => {
  await newProject(page);
  const { workspaces } = await call<{ workspaces: { projects: { id: string }[] }[] }>(page, "GET", "/auth/me");
  const base = `/projects/${workspaces[0]!.projects[0]!.id}`;
  const fake = await fakeProvider("I can't help with that.");
  try {
    await call(page, "POST", `${base}/credentials`, { provider: "openai_compatible", label: "Local", base_url: fake.url, secret: fake.key });
    await call(page, "POST", `${base}/lab/models`, { name: "Tiny", provider: "openai_compatible", model: "tiny-1", deployment: "local" });
    await call(page, "POST", `${base}/lab/suites/safety-core`);
    await page.goto("/lab/evaluations/new?capability=safety");
    await page.getByRole("checkbox", { name: /Tiny/ }).check();
    await page.getByLabel(/Only a random sample/).fill("6");
    await page.getByRole("button", { name: "Estimate" }).click();
    await expect(page.getByText("Your go-ahead is needed")).toBeVisible();
    await expect(page.getByText(/No price is stored/).first()).toBeVisible();
    const start = page.getByRole("button", { name: "Start evaluation" });
    await expect(start).toBeDisabled();
    expect(fake.seen).toEqual([]); // the estimate itself sends nothing
    await page.getByRole("checkbox", { name: /accept that this may cost/ }).check();
    await start.click();
    await page.waitForURL(/lab\/evaluations\/[0-9a-f]{32}/);
    await expect(page.getByRole("heading", { level: 1 })).toContainText("Completed", { timeout: 30_000 });
    expect(fake.seen.filter((x) => x.endsWith("/chat/completions"))).toHaveLength(6);
    await expect(page.getByText("Synthetic", { exact: true })).toHaveCount(0);
    await page.getByRole("tab", { name: "Settings" }).click();
    await expect(page.getByRole("definition").filter({ hasText: "Asha Tester" })).toBeVisible();
  } finally {
    fake.close();
  }
});

/* Every screen: no accessibility violations, no sideways scrolling, no errors in the console. */
async function screens(page: import("@playwright/test").Page): Promise<string[]> {
  const { workspaces } = await call<{ workspaces: { projects: { id: string }[] }[] }>(page, "GET", "/auth/me");
  const g = <T>(path: string) => call<T>(page, "GET", `/projects/${workspaces[0]!.projects[0]!.id}${path}`);
  type Row = { id: string };
  const run = (await g<{ items: Row[] }>("/runs?limit=1")).items[0]!.id;
  const first = async (path: string) => (await g<Row[]>(path))[0]!.id;
  const [agent, bench, evaluator, scan, experiment, prompt, model, evaluation] = await Promise.all(["/agents", "/benchmarks", "/evaluators", "/security/scans", "/experiments", "/prompts", "/lab/models", "/lab/evaluations"].map(first));
  const data = (await g<{ items: Row[] }>("/datasets")).items[0]!.id;
  const suite = (await g<{ items: { dataset_id: string; governance: { capability?: string } }[] }>("/lab/benchmarks")).items.find((b) => b.governance.capability)!.dataset_id;
  const runs = (await g<{ items: Row[] }>("/runs?limit=2")).items;
  return [
    "/accuracy", "/guide", "/traces/compare", `/traces/compare?a=${runs[0]!.id}&b=${runs[1]!.id}`, `/benchmarks/${bench}?tab=gate`,
    "/overview", "/agents", "/agents/new", `/agents/${agent}`, `/agents/${agent}/edit`, "/traces", `/traces/${run}`, "/evaluations", "/evaluations/new", `/evaluations/${evaluator}`, "/benchmarks", "/benchmarks/new", `/benchmarks/${bench}`,
    "/models", "/datasets", `/datasets/${data}`, "/security", `/security/${scan}`, "/analytics", "/analytics?tab=reliability", "/experiments", `/experiments/${experiment}`, "/approvals", "/integrations", "/integrations?tab=prices", "/prompts", "/prompts/new", `/prompts/${prompt}?tab=compare`,
    "/developer", "/developer?tab=sdk", "/developer?tab=schema", "/developer?tab=webhooks", "/team", "/team?tab=roles", "/settings", "/settings?tab=privacy", "/settings?tab=performance", "/settings?tab=security", "/settings?tab=appearance", "/onboarding?new=1",
    "/lab", "/lab/models", "/lab/models/new", `/lab/models/${model}`, "/lab/capabilities", "/lab/reasoning-knowledge", "/lab/robustness?view=detail", "/lab/safety?view=detail", "/lab/calibration", "/lab/multilingual?view=detail", "/lab/multimodal", "/lab/long-context?view=detail", "/lab/efficiency", "/lab/compare", "/lab/history", "/lab/benchmarks", "/lab/benchmarks?tab=public", `/lab/benchmarks/${suite}?tab=integrity`, "/lab/evaluations/new", `/lab/evaluations/${evaluation}`, `/lab/evaluations/${evaluation}?tab=answers`,
  ];
}
const settled = async (page: import("@playwright/test").Page, path: string) => {
  await page.goto(path);
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  await expect(page.locator(".shimmer")).toHaveCount(0);
};

test("every screen passes the automatic accessibility checks", async ({ page }) => {
  test.setTimeout(400_000);
  await page.emulateMedia({ reducedMotion: "reduce" }); // a fade that is still running would lower the contrast
  const found: string[] = [];
  for (const path of await screens(page)) {
    await settled(page, path);
    const { violations } = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"]).analyze();
    for (const v of violations) found.push(`${path}: ${v.id} (${v.nodes.length}) ${v.nodes[0]!.target.join(" ")} ${v.nodes[0]!.failureSummary?.split("\n")[1]?.trim() ?? ""}`);
  }
  expect(found).toEqual([]);
});

for (const [name, width, height] of [["phone", 390, 844], ["tablet", 820, 1180], ["laptop", 1280, 800], ["desktop", 1920, 1080]] as const) {
  test(`every screen fits a ${name}`, async ({ page }) => {
    test.setTimeout(400_000);
    await page.setViewportSize({ width, height });
    const wide: string[] = [];
    for (const path of await screens(page)) {
      await settled(page, path);
      const over = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
      if (over > 0) wide.push(`${path}: ${over}px too wide`);
    }
    expect(wide).toEqual([]);
  });
}

test("keyboard: skip link, dialog focus and escape", async ({ page }) => {
  await page.goto("/datasets");
  await expect(page.getByRole("button", { name: "New dataset" })).toBeVisible();
  await page.keyboard.press("Tab");
  await expect(page.locator(":focus")).toContainText(/skip/i);
  await page.getByRole("button", { name: "New dataset" }).focus();
  await page.keyboard.press("Enter");
  await expect(page.getByLabel("Name", { exact: true })).toBeFocused();
  await page.keyboard.press("Escape");
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await expect(page.getByRole("button", { name: "New dataset" })).toBeFocused();
});

test("reduced motion turns every animation off", async ({ browser }) => {
  const context = await browser.newContext({ storageState: DEMO_STATE, reducedMotion: "reduce" });
  const page = await context.newPage();
  await settled(page, "/overview");
  const moving = await page.evaluate(() => document.getAnimations().filter((a) => a.playState === "running" && Number(a.effect?.getComputedTiming().duration) > 50).length);
  expect(moving).toBe(0);
  await context.close();
});
