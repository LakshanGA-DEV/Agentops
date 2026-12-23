import { expect, type Locator, type Page } from "@playwright/test";
import { createServer } from "node:http";

export const PASSWORD = "correct horse battery";
export const DEMO_STATE = "test-results/demo-state.json";
let counter = 0;
export const unique = (name: string) => `${name} ${Date.now().toString(36)}${process.env.TEST_WORKER_INDEX ?? ""}${counter++}`;

/** Fails a test when the page logs an error, throws, or gets an unexpected server error. */
export function watch(page: Page): string[] {
  const problems: string[] = [];
  page.on("pageerror", (e) => problems.push(`exception: ${e.message}`));
  page.on("response", (r) => { if (r.status() >= 500) problems.push(`${r.status()} ${r.url()}`); });
  page.on("console", (m) => { if (m.type() === "error" && !m.text().includes("Failed to load resource")) problems.push(m.text()); });
  return problems;
}

/** A new person with an empty project that uses the simulator. */
export async function newProject(page: Page): Promise<{ email: string; project: string }> {
  const email = `${unique("user").replace(/\s/g, "-")}@example.com`;
  await page.goto("/signup");
  await page.getByLabel("Name").fill("Asha Tester");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill(PASSWORD);
  await page.getByRole("button", { name: "Create account" }).click();
  await page.waitForURL("**/onboarding");
  const made = await call<{ id: string }>(page, "POST", "/workspaces", { name: "Test workspace" });
  const project = await call<{ id: string }>(page, "POST", "/projects", { workspace_id: made.id, name: "Support" });
  await page.goto("/overview");
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  return { email, project: project.id };
}

/** An API call with the page's own session. */
export async function call<T>(page: Page, method: string, path: string, body?: unknown): Promise<T> {
  const response = await page.request.fetch(`/api/v1${path}`, { method, headers: { "X-AgentOps-CSRF": "1" }, data: body });
  expect(response.ok(), `${method} ${path}: ${response.status()} ${await response.text().catch(() => "")}`).toBeTruthy();
  return response.json() as Promise<T>;
}

export async function pickFile(input: Locator, name: string, content: string) {
  await input.setInputFiles({ name, mimeType: "text/plain", buffer: Buffer.from(content) });
}

/** Clicks and returns the text of the file that is downloaded. */
export async function downloaded(page: Page, button: Locator): Promise<{ name: string; text: string }> {
  const [file] = await Promise.all([page.waitForEvent("download"), button.click()]);
  const stream = await file.createReadStream();
  const parts: Buffer[] = [];
  for await (const part of stream) parts.push(part as Buffer);
  return { name: file.suggestedFilename(), text: Buffer.concat(parts).toString("utf8") };
}

/** A stand-in for an OpenAI-style server on this machine. It checks the key and answers one fixed sentence. */
export async function fakeProvider(reply: string): Promise<{ url: string; key: string; seen: string[]; close: () => void }> {
  const seen: string[] = [];
  const key = "right-key-123456";
  const server = createServer((request, response) => {
    request.resume();
    request.on("end", () => {
      seen.push(`${request.method} ${request.url}`);
      const ok = request.headers.authorization === `Bearer ${key}`;
      response.writeHead(ok ? 200 : 401, { "Content-Type": "application/json" });
      response.end(JSON.stringify(!ok ? { error: { message: "Incorrect API key" } } : request.url?.endsWith("/models") ? { data: [{ id: "tiny-1" }] } : { id: "x", model: "tiny-1", choices: [{ message: { role: "assistant", content: reply }, finish_reason: "stop" }], usage: { prompt_tokens: 12, completion_tokens: 5 } }));
    });
  });
  await new Promise<void>((done) => server.listen(0, "127.0.0.1", done));
  return { url: `http://127.0.0.1:${(server.address() as { port: number }).port}/v1`, key, seen, close: () => server.close() };
}
