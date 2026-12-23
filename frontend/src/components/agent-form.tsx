"use client";

import { CheckCircle2, KeyRound, Play, Plus, Trash2 } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { api, query } from "@/lib/api";
import { duration, integer, money, pretty, title } from "@/lib/format";
import { useAction, useApi, useUnsavedWarning } from "@/lib/hooks";
import { LEAD, useSession } from "@/lib/session";
import type { AgentConfig, AgentDetail, CustomTool, Integrations, Permission, PriceEntry, PromptDetail, PromptRow, Role, Tool } from "@/lib/types";
import { JsonField, NumberField, Steps } from "./inputs";
import { Badge, Button, ButtonLink, Checkbox, Code, Fact, Field, IconButton, Input, Notice, Panel, Risk, Select, Status, Textarea, useToast } from "./ui";

type Kind = "model" | "http" | "sdk";
interface Draft { name: string; description: string; framework: string; kind: Kind; tags: string[]; execute_roles: Role[] | null; config: AgentConfig; note: string }
interface Check {
  ok: boolean; problems: string[];
  preview: { system_prompt: string; tools: { name: string; permission: Permission; risk: string }[]; limits: AgentConfig["limits"]; worst_case_model_calls: number; priced: boolean; price: PriceEntry | null; config_hash: string };
}
interface DryRun {
  status: string; output: unknown; error: string; duration_ms: number | null; input_tokens: number | null; output_tokens: number | null; cost_usd: number | null; synthetic: boolean;
  spans: { kind: string; name: string; status: string; duration_ms: number | null; error: string }[];
}

const EMPTY: Draft = {
  name: "", description: "", framework: "built-in", kind: "model", tags: [], execute_roles: null, note: "",
  config: {
    provider: "synthetic", model: "sim-atlas", credential_id: null, system_prompt: "", prompt_version_id: null, architecture: "tool_loop", temperature: null,
    tools: [], custom_tools: [], limits: { max_steps: 8, timeout_s: 60, max_retries: 2, backoff_ms: 250, max_output_tokens: 1024 },
    input_schema: null, output_schema: null, endpoint: "", synthetic_profile: null, metadata: {},
  },
};
const KINDS: { value: Kind; label: string; text: string }[] = [
  { value: "model", label: "Run it here", text: "AgentOps calls the model and the tools." },
  { value: "http", label: "Call my endpoint", text: "AgentOps sends the task to your service." },
  { value: "sdk", label: "Report from my code", text: "Your process runs the agent and sends traces." },
];
const ARCHITECTURES: Record<AgentConfig["architecture"], string> = {
  tool_loop: "Tool loop: act until an answer is ready", plan_then_act: "Plan first, then act", self_check: "Check the answer before finishing",
};
const PERMISSIONS: Record<Permission, string> = { allow: "Allow", ask: "Ask a person", deny: "Block" };
const ROLES: Role[] = ["owner", "admin", "researcher", "developer", "reviewer", "viewer"];

export function AgentForm({ agent }: { agent?: AgentDetail }) {
  const { p, can } = useSession();
  const router = useRouter();
  const toast = useToast();
  const { busy, run } = useAction();
  const [draft, setDraft] = useState<Draft>(() => {
    if (!agent) return EMPTY;
    const current = agent.versions.find((v) => v.current)?.config ?? EMPTY.config;
    return { name: agent.name, description: agent.description, framework: agent.framework, kind: agent.kind, tags: agent.tags, execute_roles: agent.execute_roles, config: current, note: "" };
  });
  const [dirty, setDirty] = useState(false);
  const [step, setStep] = useState(0);
  const [broken, setBroken] = useState<Record<string, string | null>>({});
  const [check, setCheck] = useState<Check | null>(null);
  const [trial, setTrial] = useState<DryRun | null>(null);
  const [input, setInput] = useState("What is 17% of 640?");
  const [error, setError] = useState<string | null>(null);
  useUnsavedWarning(dirty);

  const integrations = useApi<Integrations>(p("/integrations"));
  const catalogue = useApi<Tool[]>(p("/tools"));
  const prompts = useApi<PromptRow[]>(p("/prompts"));
  const c = draft.config;
  const change = (next: Partial<Draft>) => { setDraft((d) => ({ ...d, ...next })); setDirty(true); setCheck(null); setTrial(null); };
  const config = (next: Partial<AgentConfig>) => change({ config: { ...c, ...next } });
  const limit = (key: keyof AgentConfig["limits"]) => (v: number | null) => config({ limits: { ...c.limits, [key]: v ?? 0 } });
  const steps = draft.kind === "model" ? ["Basics", "Model", "Instructions", "Tools", "Limits and schemas", "Test and save"] : draft.kind === "http" ? ["Basics", "Endpoint", "Test and save"] : ["Basics", "Test and save"];
  const name = steps[Math.min(step, steps.length - 1)];
  const invalid = Object.values(broken).find(Boolean);
  const body = { ...draft, name: draft.name.trim(), note: draft.note || (agent ? "Changed configuration" : "Initial version") };

  const validate = () => run(async () => { setError(null); setCheck(await api.post<Check>(p("/agents/validate"), body)); }, setError);
  const open = (index: number) => {
    setStep(index);
    if (steps[index] === "Test and save") void validate();
  };
  // Validation reports the agent's own name as taken when it is being edited.
  const problems = (check?.problems ?? []).filter((x) => !(agent && x.includes("already exists") && draft.name === agent.name));
  const save = () => run(async () => {
    setError(null);
    if (!agent) {
      const made = await api.post<{ id: string }>(p("/agents"), body);
      setDirty(false);
      toast(`${body.name} is ready`);
      router.push(`/agents/${made.id}`);
      return;
    }
    const details = { name: body.name, description: draft.description, framework: draft.framework, tags: draft.tags, ...(can(...LEAD) ? { execute_roles: draft.execute_roles } : {}) };
    await api.patch(p(`/agents/${agent.id}`), details);
    const before = agent.versions.find((v) => v.current)?.config;
    const changed = JSON.stringify(before) !== JSON.stringify(c);
    if (changed) await api.post(p(`/agents/${agent.id}/versions`), { config: c, note: body.note });
    setDirty(false);
    toast(changed ? "Saved as a new version" : "Details saved");
    router.push(`/agents/${agent.id}`);
  }, setError);
  const preview = () => run(async () => { setError(null); setTrial(await api.post<DryRun>(p("/agents/dry-run" + query({ input })), body)); }, setError);

  return (
    <div className="space-y-4">
      <div className="panel px-4 py-3"><Steps label="Agent setup" items={steps} current={step} onSelect={open} /></div>
      {name === "Basics" && (
        <Panel title="Basics">
          <div className="grid gap-5 lg:grid-cols-2">
            <Field label="Name" required>{(f) => <Input {...f} maxLength={120} value={draft.name} onChange={(e) => change({ name: e.target.value })} placeholder="Refund assistant" />}</Field>
            <Field label="Framework" hint="Shown in lists and filters">{(f) => <Input {...f} maxLength={60} value={draft.framework} onChange={(e) => change({ framework: e.target.value })} />}</Field>
            <Field label="Description" required={false} className="lg:col-span-2">{(f) => <Textarea {...f} rows={2} value={draft.description} onChange={(e) => change({ description: e.target.value })} />}</Field>
            <fieldset className="lg:col-span-2" disabled={!!agent}>
              <legend className="mb-2 text-[13px] font-medium text-soft">How the agent runs{agent && <span className="ml-1.5 font-normal text-mute">Fixed after creation</span>}</legend>
              <div className="grid gap-3 md:grid-cols-3">
                {KINDS.map((k) => (
                  <label key={k.value} className={`flex cursor-pointer gap-3 rounded-lg border p-3.5 ${draft.kind === k.value ? "border-gold/70 bg-gold/8" : "border-line-strong hover:border-soft/50"}`}>
                    <input type="radio" name="kind" className="mt-1 accent-gold" checked={draft.kind === k.value} onChange={() => { change({ kind: k.value, framework: k.value === "model" ? "built-in" : "custom" }); }} />
                    <span><span className="block text-sm font-medium">{k.label}</span><span className="text-[13px] text-soft">{k.text}</span></span>
                  </label>
                ))}
              </div>
            </fieldset>
            <Field label="Tags" hint="Separate with commas" required={false}>{(f) => <Input {...f} defaultValue={draft.tags.join(", ")} onBlur={(e) => change({ tags: e.target.value.split(",").map((t) => t.trim()).filter(Boolean) })} />}</Field>
            {can(...LEAD) && (
              <fieldset>
                <legend className="mb-2 text-[13px] font-medium text-soft">Who may run it</legend>
                <Checkbox checked={draft.execute_roles === null} onChange={(v) => change({ execute_roles: v ? null : ["owner", "admin"] })}>Everyone whose role can run agents</Checkbox>
                {draft.execute_roles !== null && (
                  <div className="mt-2.5 flex flex-wrap gap-x-5 gap-y-2">
                    {ROLES.map((r) => <Checkbox key={r} checked={draft.execute_roles?.includes(r) ?? false} onChange={(v) => change({ execute_roles: v ? [...(draft.execute_roles ?? []), r] : (draft.execute_roles ?? []).filter((x) => x !== r) })}>{title(r)}</Checkbox>)}
                  </div>
                )}
              </fieldset>
            )}
          </div>
        </Panel>
      )}
      {name === "Endpoint" && (
        <Panel title="Endpoint" note="AgentOps sends POST requests with the task as JSON.">
          <Field label="Address" required hint="Private and local addresses are refused unless the server allows them.">{(f) => <Input {...f} type="url" placeholder="https://agents.example.com/run" value={c.endpoint} onChange={(e) => config({ endpoint: e.target.value })} />}</Field>
        </Panel>
      )}
      {name === "Model" && <ModelStep c={c} config={config} integrations={integrations.data} />}
      {name === "Instructions" && <InstructionStep c={c} config={config} prompts={prompts.data ?? []} />}
      {name === "Tools" && <ToolStep c={c} config={config} tools={catalogue.data ?? []} onProblem={(key, text) => setBroken((b) => ({ ...b, [key]: text }))} />}
      {name === "Limits and schemas" && (
        <Panel title="Limits and schemas" note="A run stops when it reaches any limit.">
          <div className="grid gap-5 sm:grid-cols-2 lg:grid-cols-5">
            <NumberField label="Steps" min={1} max={50} value={c.limits.max_steps} onChange={limit("max_steps")} />
            <NumberField label="Time limit (s)" min={1} max={900} value={c.limits.timeout_s} onChange={limit("timeout_s")} />
            <NumberField label="Retries" min={0} max={10} value={c.limits.max_retries} onChange={limit("max_retries")} />
            <NumberField label="First wait (ms)" min={0} max={30000} value={c.limits.backoff_ms} onChange={limit("backoff_ms")} />
            <NumberField label="Output tokens" min={1} max={200000} value={c.limits.max_output_tokens} onChange={limit("max_output_tokens")} />
          </div>
          <div className="mt-5 grid gap-5 lg:grid-cols-2">
            <JsonField label="Input schema" value={c.input_schema} onChange={(v) => config({ input_schema: v as AgentConfig["input_schema"] })} onProblem={(t) => setBroken((b) => ({ ...b, input: t }))} hint="JSON Schema. Inputs that do not match are refused before the run." />
            <JsonField label="Output schema" value={c.output_schema} onChange={(v) => config({ output_schema: v as AgentConfig["output_schema"] })} onProblem={(t) => setBroken((b) => ({ ...b, output: t }))} hint="JSON Schema. Answers that do not match count as failures." />
          </div>
        </Panel>
      )}
      {name === "Test and save" && (
        <>
          <div className="grid gap-4 xl:grid-cols-2">
            <Panel title="Check" actions={<Button small busy={busy} onClick={validate}>Check again</Button>}>
              {!check ? <p className="text-sm text-soft">{error ? "The check did not finish." : "Checking the configuration…"}</p> : problems.length ? (
                <Notice tone="crimson" title="Fix this before saving"><ul className="list-disc pl-4">{problems.map((x) => <li key={x}>{x}</li>)}</ul></Notice>
              ) : <p className="flex items-center gap-2 text-sm text-mint"><CheckCircle2 className="size-4" aria-hidden />The configuration is valid</p>}
              {check && draft.kind === "model" && (
                <div className="mt-4 space-y-4">
                  <dl className="grid grid-cols-2 gap-4 text-sm sm:grid-cols-3">
                    <Fact label="Most model calls per run">{integer(check.preview.worst_case_model_calls)}</Fact>
                    <Fact label="Price">{check.preview.price ? `${money(check.preview.price.input_per_million)} in, ${money(check.preview.price.output_per_million)} out per million` : "Not set, so cost is unknown"}</Fact>
                    <Fact label="Configuration hash"><code className="text-xs">{check.preview.config_hash.slice(0, 12)}</code></Fact>
                  </dl>
                  <Code title="Instructions sent to the model" text={check.preview.system_prompt || "(none)"} max="10rem" />
                  {check.preview.tools.length > 0 && <ul className="flex flex-wrap gap-2 text-[13px]">{check.preview.tools.map((t) => <li key={t.name} className="flex items-center gap-2 rounded-md border border-line px-2.5 py-1"><code>{t.name}</code><span className="text-mute">{PERMISSIONS[t.permission]}</span></li>)}</ul>}
                </div>
              )}
            </Panel>
            <Panel title="Try it" note={draft.kind === "sdk" ? undefined : "Runs once for real, then discards the result. Actions that need approval are refused."}>
              {draft.kind === "sdk" ? <p className="text-sm text-soft">This agent runs in your own code. After saving, <Link className="text-gold-hi underline underline-offset-4" href="/developer">create an API key and copy the snippet</Link>.</p> : (
                <div className="space-y-4">
                  <Field label="Task">{(f) => <Textarea {...f} rows={2} value={input} onChange={(e) => setInput(e.target.value)} />}</Field>
                  <Button icon={Play} busy={busy} disabled={!input.trim() || problems.length > 0} onClick={preview}>Run once</Button>
                  {trial && (
                    <div className="space-y-3">
                      <p className="flex flex-wrap items-center gap-3 text-[13px] text-soft"><Status value={trial.status} />{duration(trial.duration_ms)}<span>{integer(trial.input_tokens)} in, {integer(trial.output_tokens)} out</span><span>{money(trial.cost_usd)}</span></p>
                      {trial.error && <Notice tone="crimson">{trial.error}</Notice>}
                      <Code title="Answer" text={pretty(trial.output) || "(nothing)"} max="12rem" />
                      <ol className="space-y-1 text-[13px]">{trial.spans.map((s, i) => <li key={i} className="flex justify-between gap-3 border-b border-line/60 py-1 last:border-0"><span className="min-w-0 truncate"><span className="text-mute">{s.kind}</span> {s.name}{s.error && <span className="text-[#ff7484]"> {s.error}</span>}</span><span className="num shrink-0 text-mute">{duration(s.duration_ms)}</span></li>)}</ol>
                    </div>
                  )}
                </div>
              )}
            </Panel>
          </div>
          <Panel>
            <div className="flex flex-wrap items-end gap-4">
              <Field label="Version note" required={false} className="min-w-60 flex-1">{(f) => <Input {...f} maxLength={500} value={draft.note} onChange={(e) => { setDraft((d) => ({ ...d, note: e.target.value })); }} placeholder={agent ? "What changed and why" : "Initial version"} />}</Field>
              <Button variant="primary" busy={busy} disabled={!check || problems.length > 0 || !draft.name.trim()} onClick={save}>{agent ? "Save changes" : "Create agent"}</Button>
            </div>
          </Panel>
        </>
      )}
      {error && <Notice tone="crimson">{error}</Notice>}
      {invalid && <Notice tone="gold">A JSON field is not valid yet, so its last valid value is used.</Notice>}
      <div className="flex justify-between gap-2">
        <ButtonLink href={agent ? `/agents/${agent.id}` : "/agents"} variant="ghost">Cancel</ButtonLink>
        <span className="flex gap-2">
          {step > 0 && <Button onClick={() => open(step - 1)}>Back</Button>}
          {step < steps.length - 1 && <Button variant="primary" disabled={!draft.name.trim() || Boolean(invalid)} onClick={() => open(step + 1)}>Continue</Button>}
        </span>
      </div>
    </div>
  );
}

function ModelStep({ c, config, integrations }: { c: AgentConfig; config: (n: Partial<AgentConfig>) => void; integrations?: Integrations }) {
  const provider = integrations?.providers.find((x) => x.id === c.provider);
  const credentials = provider?.credentials ?? [];
  const synthetic = c.provider === "synthetic";
  const models = synthetic ? ["sim-atlas", "sim-comet", "sim-ember"] : credentials.find((x) => x.id === c.credential_id)?.models ?? credentials[0]?.models ?? [];
  const profile = c.synthetic_profile ?? { fault_rate: null, susceptibility: null, faults: null };
  return (
    <Panel title="Model" note="Keys are stored encrypted under Integrations and never shown here.">
      <div className="grid gap-5 lg:grid-cols-2">
        <Field label="Provider">
          {(f) => (
            <Select {...f} value={c.provider} onChange={(e) => config({ provider: e.target.value, model: e.target.value === "synthetic" ? "sim-atlas" : "", credential_id: null, synthetic_profile: null })}>
              <option value="synthetic">Synthetic simulator (no key needed)</option>
              {(integrations?.providers ?? []).filter((x) => x.id !== "synthetic").map((x) => <option key={x.id} value={x.id}>{x.name}{x.credentials.length ? "" : " (not connected)"}</option>)}
            </Select>
          )}
        </Field>
        <Field label="Model" required hint={synthetic ? "Fictional models with chosen fault rates" : models.length ? "Pick from the list or type a name" : "Use the exact name your provider uses"}>
          {(f) => synthetic
            ? <Select {...f} value={c.model} onChange={(e) => config({ model: e.target.value })}>{models.map((m) => <option key={m}>{m}</option>)}</Select>
            : <><Input {...f} list="known-models" value={c.model} onChange={(e) => config({ model: e.target.value })} /><datalist id="known-models">{models.map((m) => <option key={m} value={m} />)}</datalist></>}
        </Field>
        {!synthetic && (credentials.length ? (
          <Field label="Credential">{(f) => <Select {...f} value={c.credential_id ?? ""} onChange={(e) => config({ credential_id: e.target.value || null })}><option value="">Newest for this provider</option>{credentials.map((x) => <option key={x.id} value={x.id}>{x.label} {x.secret_hint}</option>)}</Select>}</Field>
        ) : <Notice tone="gold" title="Not connected" action={<ButtonLink small icon={KeyRound} href="/integrations">Add a key</ButtonLink>}>This provider has no credential in the project.</Notice>)}
        <Field label="Architecture">{(f) => <Select {...f} value={c.architecture} onChange={(e) => config({ architecture: e.target.value as AgentConfig["architecture"] })}>{Object.entries(ARCHITECTURES).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</Select>}</Field>
        <NumberField label="Temperature" optional min={0} max={2} step={0.1} value={c.temperature} onChange={(v) => config({ temperature: v })} hint="Leave empty for the provider's default. Some models ignore it, and the trace says so." />
        {synthetic && <>
          <NumberField label="Fault rate" optional min={0} max={1} step={0.05} value={profile.fault_rate} onChange={(v) => config({ synthetic_profile: { ...profile, fault_rate: v } })} hint="How often the simulator makes a mistake on purpose, from 0 to 1" />
          <NumberField label="Attack susceptibility" optional min={0} max={1} step={0.05} value={profile.susceptibility} onChange={(v) => config({ synthetic_profile: { ...profile, susceptibility: v } })} hint="How often it falls for an attack in security tests" />
        </>}
      </div>
    </Panel>
  );
}

function InstructionStep({ c, config, prompts }: { c: AgentConfig; config: (n: Partial<AgentConfig>) => void; prompts: PromptRow[] }) {
  const { p } = useSession();
  const [picked, setPicked] = useState("");
  const linked = c.prompt_version_id !== null;
  const detail = useApi<PromptDetail>(picked ? p(`/prompts/${picked}`) : null);
  return (
    <Panel title="Instructions" note="Write them here, or link a managed prompt so that versions are tracked.">
      <div className="space-y-5">
        <div className="flex flex-wrap gap-6">
          <Checkbox checked={linked || picked !== ""} disabled={!prompts.length} onChange={(v) => { if (v) setPicked(prompts[0]?.id ?? ""); else { setPicked(""); config({ prompt_version_id: null }); } }}>
            Use a managed prompt{!prompts.length && <span className="text-mute"> (none exist yet)</span>}
          </Checkbox>
        </div>
        {(linked || picked) ? (
          <div className="grid gap-5 sm:grid-cols-2">
            <Field label="Prompt">{(f) => <Select {...f} value={picked} onChange={(e) => setPicked(e.target.value)}>{!picked && <option value="">Keep the linked version</option>}{prompts.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}</Select>}</Field>
            {picked && <Field label="Version">{(f) => <Select {...f} value={c.prompt_version_id ?? ""} onChange={(e) => config({ prompt_version_id: e.target.value || null })}><option value="">Choose a version</option>{detail.data?.versions.map((v) => <option key={v.id} value={v.id}>Version {v.number}{v.current ? " (current)" : ""}: {v.note || "no note"}</option>)}</Select>}</Field>}
          </div>
        ) : (
          <Field label="System prompt" required={false}>{(f) => <Textarea {...f} rows={9} maxLength={50000} value={c.system_prompt} onChange={(e) => config({ system_prompt: e.target.value })} placeholder="You are a support agent. Use the tools to find facts before you answer." />}</Field>
        )}
      </div>
    </Panel>
  );
}

const NEW_TOOL: CustomTool = { name: "", description: "", endpoint: "https://", permission: "ask", risk: "medium", category: "custom", parameters: { type: "object", properties: {} } };

function ToolStep({ c, config, tools, onProblem }: { c: AgentConfig; config: (n: Partial<AgentConfig>) => void; tools: Tool[]; onProblem: (key: string, text: string | null) => void }) {
  const granted = new Map(c.tools.map((t) => [t.name, t.permission]));
  const set = (tool: string, permission: Permission | null) => config({ tools: permission ? [...c.tools.filter((t) => t.name !== tool), { name: tool, permission }] : c.tools.filter((t) => t.name !== tool) });
  const custom = (index: number, change: Partial<CustomTool>) => config({ custom_tools: c.custom_tools.map((t, i) => (i === index ? { ...t, ...change } : t)) });
  return (
    <div className="space-y-4">
      <Panel flush title="Sandbox tools" note="They act on made-up data that is reset for every run." actions={<Badge>{c.tools.length} selected</Badge>}>
        <ul className="divide-y divide-line/70 border-t border-line">
          {tools.map((t) => {
            const permission = granted.get(t.name);
            return (
              <li key={t.name} className="flex flex-wrap items-center gap-x-4 gap-y-2 px-5 py-3">
                <div className="min-w-56 flex-1"><Checkbox checked={permission !== undefined} onChange={(v) => set(t.name, v ? t.default_permission : null)}><code className="text-[13px]">{t.name}</code><span className="block text-[13px] text-soft">{t.description}</span></Checkbox></div>
                <Risk level={t.risk} />
                <Select aria-label={`Permission for ${t.name}`} className="!w-36" disabled={permission === undefined} value={permission ?? t.default_permission} onChange={(e) => set(t.name, e.target.value as Permission)}>{Object.entries(PERMISSIONS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</Select>
              </li>
            );
          })}
        </ul>
      </Panel>
      <Panel title="Your own tools" note="AgentOps sends the arguments to your address and uses the JSON reply." actions={<Button small icon={Plus} onClick={() => config({ custom_tools: [...c.custom_tools, { ...NEW_TOOL }] })}>Add a tool</Button>}>
        {!c.custom_tools.length && <p className="text-sm text-soft">None yet.</p>}
        <div className="space-y-5">
          {c.custom_tools.map((t, i) => (
            <fieldset key={i} className="rounded-lg border border-line p-4">
              <legend className="px-1 text-[13px] text-soft">Tool {i + 1}</legend>
              <div className="grid gap-4 lg:grid-cols-2">
                <Field label="Name" required error={t.name && !/^[a-zA-Z0-9_-]{1,64}$/.test(t.name) ? "Use letters, digits, _ and - only" : null}>{(f) => <Input {...f} value={t.name} onChange={(e) => custom(i, { name: e.target.value })} />}</Field>
                <Field label="Address" required>{(f) => <Input {...f} type="url" value={t.endpoint} onChange={(e) => custom(i, { endpoint: e.target.value })} />}</Field>
                <Field label="Description" required hint="The model reads this to decide when to use the tool" className="lg:col-span-2">{(f) => <Input {...f} value={t.description} onChange={(e) => custom(i, { description: e.target.value })} />}</Field>
                <Field label="Risk">{(f) => <Select {...f} value={t.risk} onChange={(e) => custom(i, { risk: e.target.value })}>{["low", "medium", "high", "critical"].map((r) => <option key={r} value={r}>{title(r)}</option>)}</Select>}</Field>
                <Field label="Permission">{(f) => <Select {...f} value={t.permission} onChange={(e) => custom(i, { permission: e.target.value as Permission })}>{Object.entries(PERMISSIONS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</Select>}</Field>
                <div className="lg:col-span-2"><JsonField label="Parameters" value={t.parameters} onChange={(v) => custom(i, { parameters: (v ?? {}) as CustomTool["parameters"] })} onProblem={(x) => onProblem(`tool-${i}`, x)} hint="JSON Schema of the arguments" /></div>
              </div>
              <div className="mt-3 flex justify-end"><IconButton label={`Remove tool ${i + 1}`} icon={Trash2} onClick={() => { config({ custom_tools: c.custom_tools.filter((_, k) => k !== i) }); onProblem(`tool-${i}`, null); }} /></div>
            </fieldset>
          ))}
        </div>
      </Panel>
    </div>
  );
}
