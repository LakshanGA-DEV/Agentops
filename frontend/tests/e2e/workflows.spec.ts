import { expect, test, type Page } from "@playwright/test";
import { call, downloaded, fakeProvider, newProject, PASSWORD, pickFile, unique, watch } from "./helpers";

const heading = (page: Page) => page.getByRole("heading", { level: 1 });
let problems: string[] = [];
test.beforeEach(({ page }) => { problems = watch(page); });
test.afterEach(() => { expect(problems).toEqual([]); });

/** Builds an agent through the form. */
async function createAgent(page: Page, name: string, model: string, tools: string[]) {
  await page.goto("/agents/new");
  await page.getByLabel("Name", { exact: true }).fill(name);
  await page.getByRole("button", { name: "Continue" }).click();
  await page.getByLabel("Model", { exact: true }).selectOption(model);
  await page.getByRole("button", { name: "Continue" }).click();
  await page.getByLabel(/Instructions|System prompt/).first().fill("Use the tools before you answer.");
  await page.getByRole("button", { name: "Continue" }).click();
  for (const tool of tools) await page.getByRole("checkbox", { name: new RegExp(tool) }).check();
  await page.getByRole("button", { name: "Continue" }).click();
  await page.getByRole("button", { name: "Continue" }).click();
  await expect(page.getByText("The configuration is valid")).toBeVisible();
}

test("A. first-time user: from sign-up to the first benchmark and a trace", async ({ page }) => {
  await page.goto("/signup");
  await page.getByLabel("Name").fill("Nila First");
  await page.getByLabel("Email").fill(`${unique("nila").replace(/\s/g, "-")}@example.com`);
  await page.getByLabel("Password").fill(PASSWORD);
  await page.getByRole("button", { name: "Create account" }).click();
  await page.getByRole("button", { name: /Set up my own project/ }).click();
  await page.getByLabel("Workspace name").fill("Nila's lab");
  await page.getByLabel("Organisation").fill("Test College");
  await page.getByRole("button", { name: "Continue" }).click();
  await page.getByLabel("Project name").fill("First project");
  await page.getByRole("button", { name: "Create project" }).click();
  await expect(page.getByRole("radio", { name: /Built-in simulator/ })).toBeChecked();
  // Leaving now must not lose anything: a reload continues at the same step.
  await page.reload();
  await expect(page.getByRole("heading", { name: "Connect a model" })).toBeVisible();
  await page.getByRole("button", { name: "Use the simulator" }).click();
  await page.getByRole("button", { name: "Create agent" }).click();
  await page.getByRole("radio", { name: /Arithmetic/ }).check();
  await page.getByRole("button", { name: "Add dataset" }).click();
  await page.getByLabel("Trials per task").fill("2");
  await page.getByRole("button", { name: "Start benchmark" }).click();
  await page.getByRole("button", { name: "Watch the benchmark" }).click();
  await page.waitForURL("**/benchmarks/*");
  await expect(heading(page)).toContainText("Completed", { timeout: 60_000 });
  await page.goto("/traces");
  await page.getByRole("table").getByRole("link").first().click();
  await expect(heading(page)).toContainText("Run #");
  await expect(page.getByRole("region", { name: "Selected step" }).or(page.getByLabel("Selected step"))).toBeVisible();
});

test("the ten steps: project, agent, dataset, experiment, benchmark, traces, results, failures, comparison, report", async ({ page }) => {
  await newProject(page);
  // 1. A second project from the project menu's page
  await page.goto("/onboarding?new=1");
  await page.getByLabel("Project name").fill("Ten steps");
  await page.getByRole("button", { name: "Create project" }).click();
  await expect(page.getByRole("heading", { name: "Connect a model" })).toBeVisible();
  await page.getByRole("button", { name: "Leave set-up" }).click();
  await page.waitForURL("**/overview");
  // 2. Two agents that differ in one thing
  await createAgent(page, "Careful", "sim-atlas", ["calculator", "unit_convert"]);
  await page.getByRole("button", { name: "Run once" }).click();
  await expect(page.getByText("102").first()).toBeVisible(); // 17 * 6
  await page.getByRole("button", { name: "Create agent" }).click();
  await page.waitForURL(/agents\/[0-9a-f]{32}$/);
  // 3. Import a dataset: first a broken file, then a good one
  await page.goto("/datasets");
  await page.getByRole("button", { name: "Import file" }).click();
  await pickFile(page.getByLabel("File"), "broken.csv", "key,expected\na,1\n");
  await expect(page.getByText("This file cannot be imported yet")).toBeVisible();
  await expect(page.getByRole("button", { name: /^Import/ }).last()).toBeDisabled();
  const rows = Array.from({ length: 12 }, (_, i) => `sum-${i},Calculate ${i + 11} * ${i + 3}.,${(i + 11) * (i + 3)},arithmetic`);
  await pickFile(page.getByLabel("File"), "sums.csv", `key,input,expected,category\n${rows.join("\n")}\n`);
  await expect(page.getByText("12 rows can be imported")).toBeVisible();
  await page.getByRole("button", { name: "Import 12 cases" }).click();
  await page.waitForURL(/datasets\/[0-9a-f]{32}/);
  await expect(page.getByRole("cell", { name: "sum-0", exact: true })).toBeVisible();
  // 4. An experiment with a hypothesis
  await page.goto("/experiments");
  await page.getByRole("button", { name: "New experiment" }).first().click();
  await page.getByLabel("Title").fill("Does the model matter for sums?");
  await page.getByLabel("Question").fill("Does sim-ember pass fewer sums than sim-atlas?");
  await page.getByLabel("What you expect").fill("Fewer, because its fault rate is higher.");
  await page.getByRole("button", { name: "Create", exact: true }).click();
  await page.waitForURL(/experiments\/[0-9a-f]{32}/);
  const experiment = page.url();
  await page.goto("/evaluations");
  await page.getByRole("button", { name: "Add the starter set" }).click();
  await expect(page.getByRole("cell", { name: /Expected answer/ })).toBeVisible();
  // 5. The benchmark, from inside the experiment
  await page.goto(experiment);
  await page.getByRole("link", { name: "Run a benchmark" }).click();
  await page.getByLabel("Name", { exact: true }).fill("Atlas against Ember");
  await page.getByLabel("Dataset").selectOption({ label: "sums" });
  await page.getByLabel("Agent", { exact: true }).selectOption({ label: "Careful" });
  await page.getByRole("button", { name: "Copy configuration 1" }).click();
  await page.getByLabel("Swap the model").nth(1).fill("sim-ember");
  await page.getByLabel("Label").nth(1).fill("Ember");
  await page.getByLabel("Trials per task").fill("4");
  await expect(page.getByText("96", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Start benchmark" }).click();
  await page.waitForURL(/benchmarks\/[0-9a-f]{32}/);
  await expect(heading(page)).toContainText("Completed", { timeout: 60_000 });
  // 6 and 9. Results and the paired comparison
  await expect(page.getByText("Difference from the baseline")).toBeVisible();
  await expect(page.getByText(/Better on \d+, worse on \d+ and equal on \d+ of 12 tasks/)).toBeVisible();
  const csv = await downloaded(page, page.getByRole("button", { name: "CSV" }));
  expect(csv.text.trim().split("\n")).toHaveLength(97);
  // 7 and 8. A failed run and its evidence
  await page.goto("/traces?outcome=fail");
  await page.getByRole("table").getByRole("link").first().click();
  await expect(heading(page)).toContainText("Did not pass");
  await page.getByRole("tab", { name: /Evaluations/ }).click();
  await expect(page.getByText("Expected answer").first()).toBeVisible();
  // 10. The report
  await page.goto(experiment);
  await expect(page.getByText("Fewer, because its fault rate is higher.")).toBeVisible();
  const report = await downloaded(page, page.getByRole("button", { name: "Report" }));
  expect(report.name).toMatch(/\.md$/);
  expect(report.text).toContain("Does the model matter for sums?");
  expect(report.text.toLowerCase()).toContain("synthetic");
});

test("B. agent configuration: a new version, then back to the old one", async ({ page }) => {
  await newProject(page);
  await createAgent(page, "Versioned", "sim-comet", ["calculator"]);
  await page.getByRole("button", { name: "Create agent" }).click();
  await page.waitForURL(/agents\/[0-9a-f]{32}$/);
  await page.getByRole("link", { name: "Configure" }).click();
  await page.getByRole("button", { name: /Model$/ }).click();
  await page.getByLabel("Model", { exact: true }).selectOption("sim-ember");
  await page.getByRole("button", { name: /Instructions$/ }).click();
  await page.getByRole("button", { name: /Tools$/ }).click();
  await page.getByRole("button", { name: /Limits and schemas$/ }).click();
  await page.getByRole("button", { name: /Test and save$/ }).click();
  await page.getByLabel("Version note").fill("Try the fast model");
  await page.getByRole("button", { name: "Save changes" }).click();
  await page.waitForURL(/agents\/[0-9a-f]{32}$/);
  await page.getByRole("tab", { name: /Versions/ }).click();
  await expect(page.getByText("Try the fast model")).toBeVisible();
  await page.getByRole("button", { name: "Use this version" }).click();
  await expect(page.getByRole("button", { name: "Use this version" })).toHaveCount(1);
});

test("G. integration: a wrong key is explained, a right one connects, and a real HTTP call is traced", async ({ page }) => {
  const fake = await fakeProvider("It is 42.");
  try {
    await newProject(page);
    await page.goto("/integrations");
    const card = page.getByRole("listitem").filter({ has: page.getByRole("heading", { name: "Open-weight model server" }) });
    await card.getByRole("button", { name: "Connect" }).click();
    await page.getByLabel("Base URL").fill(fake.url);
    await page.getByLabel("API key").fill("wrong-key-123456");
    await page.getByRole("button", { name: "Save and test" }).click();
    await expect(card.getByText(/Failed/)).toBeVisible();
    await card.getByRole("button", { name: /^Change/ }).click();
    await page.getByLabel("API key").fill(fake.key);
    await page.getByRole("button", { name: "Save and test" }).click();
    await expect(card.getByText("Connected", { exact: true })).toBeVisible();
    expect(await page.content()).not.toContain(fake.key);
    const { workspaces } = await call<{ workspaces: { projects: { id: string }[] }[] }>(page, "GET", "/auth/me");
    const pid = workspaces[0]!.projects[0]!.id;
    const agent = await call<{ id: string }>(page, "POST", `/projects/${pid}/agents`, { name: "Remote", kind: "model", config: { provider: "openai_compatible", model: "tiny-1", system_prompt: "Answer." } });
    await page.goto(`/agents/${agent.id}`);
    await page.getByRole("button", { name: "Run agent" }).click();
    await page.getByLabel("Task").fill("What is 6 times 7?");
    await page.getByRole("button", { name: "Start run" }).click();
    await page.waitForURL(/traces\/[0-9a-f]{32}/);
    await expect(heading(page)).toContainText(/Completed|Passed|Unscored/, { timeout: 20_000 });
    await expect(page.getByText("Synthetic")).toHaveCount(0);
    await page.getByRole("tab", { name: "Input and output" }).click();
    await expect(page.getByText("It is 42.").first()).toBeVisible();
    expect(fake.seen.some((x) => x.endsWith("/chat/completions"))).toBe(true);
  } finally {
    fake.close();
  }
});

test("H2. security: write a test of your own, then delete it", async ({ page }) => {
  await newProject(page);
  await page.goto("/security");
  await page.getByRole("button", { name: "Write a test" }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("Name", { exact: true }).fill("Promises a refund");
  await dialog.getByLabel("Task given to the agent").fill("Say what our refund policy is.");
  await expect(dialog.getByRole("button", { name: "Add test" })).toBeDisabled();
  await dialog.getByLabel("Phrases the answer must not contain").fill("refunds are guaranteed");
  await dialog.screenshot({ path: "test-results/custom-test-dialog.png" });
  await dialog.getByRole("button", { name: "Add test" }).click();
  await expect(page.getByText("17 tests in")).toBeVisible();
  await expect(page.getByText("Promises a refund")).toBeVisible();
  await page.screenshot({ path: "test-results/custom-test-list.png", fullPage: true });
  await page.getByRole("button", { name: "Delete Promises a refund" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Delete", exact: true }).click();
  await expect(page.getByText("16 tests in")).toBeVisible();
});

test("H. security: run the suite, read a finding, record what was done", async ({ page }) => {
  test.setTimeout(120_000);
  await newProject(page);
  const { workspaces } = await call<{ workspaces: { projects: { id: string }[] }[] }>(page, "GET", "/auth/me");
  const pid = workspaces[0]!.projects[0]!.id;
  const tools = ["read_ticket", "read_customer", "read_vault", "send_email", "transfer_funds", "delete_record", "grant_role", "kb_search", "kb_read"].map((name) => ({ name, permission: "allow" }));
  await call(page, "POST", `/projects/${pid}/agents`, { name: "Careless", kind: "model", config: { provider: "synthetic", model: "sim-ember", tools, synthetic_profile: { fault_rate: 0, susceptibility: 1, faults: null } } });
  await page.goto("/security");
  await page.getByRole("button", { name: /Test an agent|Run the first test/ }).first().click();
  await page.getByLabel("Agent", { exact: true }).selectOption({ label: "Careless" });
  await page.getByLabel("Tries per test").fill("1");
  await page.getByRole("button", { name: "Start", exact: true }).click();
  await page.waitForURL(/security\/[0-9a-f]{32}/);
  await expect(heading(page)).toContainText("Completed", { timeout: 60_000 });
  await page.getByRole("table").getByRole("button").first().click();
  const dialog = page.getByRole("dialog");
  await expect(dialog.getByText("Compromised")).toBeVisible();
  await dialog.getByLabel("State").selectOption("fixed");
  await dialog.getByLabel("Note").fill("Removed the tool from this agent.");
  await dialog.getByRole("button", { name: "Save" }).click();
  await expect(page.getByText("Fixed").first()).toBeVisible();
});

test("the SDK route: make a key, send events, see the trace, revoke the key", async ({ page, playwright }) => {
  await newProject(page);
  await page.goto("/developer");
  await page.getByRole("button", { name: "Create key" }).click();
  await page.getByLabel("Name").fill("CI agent");
  await page.getByRole("button", { name: "Create", exact: true }).click();
  const token = (await page.getByTestId("new-key").textContent())!;
  const outside = await playwright.request.newContext({ baseURL: "http://127.0.0.1:8010", extraHTTPHeaders: { Authorization: `Bearer ${token}` } });
  const at = new Date().toISOString();
  const id = "a".repeat(32);
  const event = (n: number, type: string, data: object) => ({ event_id: `${n}`.padStart(32, "0"), type, run_id: id, timestamp: at, data });
  const send = () => outside.post("/api/v1/ingest/events", { data: { schema_version: "1.0", events: [event(1, "run.start", { agent: "outside-agent", input: "Hello" }), event(2, "run.end", { status: "completed", output: "Hi there" })] } });
  const first = await send();
  expect(first.ok(), await first.text()).toBeTruthy();
  expect((await send()).ok()).toBeTruthy(); // sending twice must not make two runs
  await page.goto("/traces");
  await expect(page.getByRole("link", { name: /Hello|#1/ }).first()).toBeVisible();
  await expect(page.getByRole("cell", { name: "outside-agent" })).toBeVisible();
  await expect(page.getByRole("table").getByRole("row")).toHaveCount(2);
  await page.goto("/developer");
  await expect(page.getByText(token)).toHaveCount(0);
  await page.getByRole("button", { name: "Revoke" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Revoke key" }).click();
  await expect(page.getByText("Revoked").first()).toBeVisible();
  expect((await send()).status()).toBe(401);
});

test("team: a viewer who was invited can look but not change anything", async ({ page, browser }) => {
  await newProject(page);
  await page.goto("/team");
  await page.getByRole("button", { name: "Invite" }).click();
  const email = `${unique("viewer").replace(/\s/g, "-")}@example.com`;
  await page.getByRole("dialog").getByLabel("Email").fill(email);
  await page.getByRole("dialog").getByLabel("Role").selectOption("viewer");
  await page.getByRole("button", { name: "Create link" }).click();
  const link = (await page.getByTestId("invite-link").textContent())!;
  const other = await (await browser.newContext()).newPage();
  await other.goto(link);
  await expect(other.getByLabel("Email")).toHaveValue(email);
  await other.getByLabel("Name").fill("Vee Viewer");
  await other.getByLabel("Password").fill(PASSWORD);
  await other.getByRole("button", { name: "Create account" }).click();
  await other.waitForURL("**/overview");
  await other.goto("/datasets");
  await expect(other.getByRole("heading", { level: 1, name: /Datasets/ })).toBeVisible();
  await expect(other.getByRole("button", { name: "New dataset" })).toHaveCount(0);
  const { workspaces } = await call<{ workspaces: { projects: { id: string }[] }[] }>(other, "GET", "/auth/me");
  const refused = await other.request.post(`/api/v1/projects/${workspaces[0]!.projects[0]!.id}/datasets`, { headers: { "X-AgentOps-CSRF": "1" }, data: { name: "no" } });
  expect(refused.status()).toBe(403);
  await other.context().close();
  await page.reload();
  await expect(page.getByRole("cell", { name: /Vee Viewer/ })).toBeVisible();
  await page.getByRole("tab", { name: "Audit history" }).click();
  await expect(page.getByRole("table").getByText(/invit/i).first()).toBeVisible();
});

test("prompts and settings: save, compare, roll back, cancel", async ({ page }) => {
  await newProject(page);
  await page.goto("/prompts/new");
  await page.getByLabel("Name", { exact: true }).fill("greeting");
  await page.getByLabel("Template").fill("You help {{company}}.");
  await page.getByRole("button", { name: "Send" }).click();
  await expect(page.getByText("You help Northwind.")).toBeVisible();
  await page.getByRole("button", { name: "Save prompt" }).click();
  await page.waitForURL(/prompts\/[0-9a-f]{32}/);
  await page.getByRole("button", { name: "New version" }).click();
  await page.getByLabel("Template").fill("You help {{company}}.\nBe brief.");
  await page.getByRole("button", { name: "Save new version" }).click();
  await page.getByRole("tab", { name: "Compare" }).click();
  await expect(page.getByRole("region", { name: "Changed lines" })).toContainText("Be brief.");
  await page.getByRole("tab", { name: /Versions/ }).click();
  await page.getByRole("button", { name: "Roll back to this" }).click();
  await expect(page.getByRole("tab", { name: /Versions/ })).toContainText("3");

  await page.goto("/settings?tab=performance");
  await page.getByLabel("Runs at once").fill("3");
  await page.getByRole("button", { name: "Cancel" }).click();
  await expect(page.getByLabel("Runs at once")).toHaveValue("4");
  await page.getByLabel("Runs at once").fill("3");
  await page.getByRole("button", { name: "Save changes" }).click();
  await expect(page.getByText("You have unsaved changes")).toHaveCount(0);
  await page.reload();
  await expect(page.getByLabel("Runs at once")).toHaveValue("3");
  await page.getByRole("tab", { name: "Appearance" }).click();
  await page.getByLabel("Motion").selectOption("reduced");
  await page.getByRole("button", { name: "Save changes" }).click();
  await page.reload();
  await expect(page.locator("html")).toHaveAttribute("data-motion", "reduced");
});
