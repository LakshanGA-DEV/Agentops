"use client";

import { useState } from "react";
import { NumberField } from "@/components/inputs";
import { PageHeader } from "@/components/shell";
import { Async, Badge, Button, Code, Confirm, Fact, Field, Input, Notice, Panel, Select, Table, Tabs, Textarea, Toggle, useToast } from "@/components/ui";
import { api } from "@/lib/api";
import { ago, browserName, dateTime, integer } from "@/lib/format";
import { useAction, useApi, useQueryState, useUnsavedWarning } from "@/lib/hooks";
import { applyPreferences, LEAD, useSession } from "@/lib/session";
import type { Project, ProjectSettings, User } from "@/lib/types";

interface Draft { name: string; description: string; settings: ProjectSettings }
type Change = (n: (d: Draft) => Draft) => void;

/** One draft for all project settings, with the same Save, Cancel and defaults on every tab. */
function SaveBar({ dirty, busy, onSave, onCancel, error }: { dirty: boolean; busy: boolean; onSave: () => void; onCancel: () => void; error: string | null }) {
  if (!dirty) return null;
  return <div className="panel animate-rise sticky bottom-4 z-20 mt-4 flex flex-wrap items-center gap-3 !border-gold/60 px-5 py-3"><p className="flex-1 text-sm">{error ? <span className="text-[#ff7484]">{error}</span> : "You have unsaved changes"}</p><Button onClick={onCancel}>Cancel</Button><Button variant="primary" busy={busy} onClick={onSave}>Save changes</Button></div>;
}

function General({ d, change, project }: { d: Draft; change: Change; project: Project }) {
  const zones = typeof Intl.supportedValuesOf === "function" ? Intl.supportedValuesOf("timeZone") : [];
  return (
    <div className="space-y-4">
      <Panel title="Project"><div className="grid gap-5 lg:grid-cols-2"><Field label="Name" required>{(f) => <Input {...f} maxLength={120} value={d.name} onChange={(e) => change((x) => ({ ...x, name: e.target.value }))} />}</Field><Field label="Time zone" hint="Used for dates on screen. Daily figures stay in UTC.">{(f) => <><Input {...f} list="zones" value={d.settings.regional.timezone} onChange={(e) => change((x) => ({ ...x, settings: { ...x.settings, regional: { ...x.settings.regional, timezone: e.target.value } } }))} /><datalist id="zones">{["UTC", ...zones].map((z) => <option key={z} value={z} />)}</datalist></>}</Field><Field label="Description" required={false} className="lg:col-span-2">{(f) => <Textarea {...f} rows={2} value={d.description} onChange={(e) => change((x) => ({ ...x, description: e.target.value }))} />}</Field></div></Panel>
      <Panel title="About"><dl className="grid grid-cols-2 gap-4 text-sm lg:grid-cols-4"><Fact label="Project ID"><code className="text-xs break-all">{project.id}</code></Fact><Fact label="Created">{dateTime(project.created_at)}</Fact><Fact label="Kind">{project.is_demo ? "Demo with synthetic data" : "Normal"}</Fact></dl></Panel>
    </div>
  );
}

function Privacy({ d, change }: { d: Draft; change: Change }) {
  const { p, can } = useSession();
  const toast = useToast();
  const { busy, run } = useAction();
  const v = d.settings.privacy;
  const set = (n: Partial<typeof v>) => change((x) => ({ ...x, settings: { ...x.settings, privacy: { ...x.settings.privacy, ...n } } }));
  const redaction = (n: Partial<typeof v.redaction>) => set({ redaction: { ...v.redaction, ...n } });
  const [sample, setSample] = useState("Write to ana@example.com or call +1 555 010 9999. Key: sk-proj-abc123def456ghi789jkl");
  const [result, setResult] = useState<string | null>(null);
  const [purge, setPurge] = useState<number | null>(null);
  return (
    <div className="space-y-4">
      <Panel title="What is stored"><Toggle label="Store inputs and outputs" hint="When off, only sizes and types are kept. Evaluators that read the answer cannot be used on those runs later." checked={v.capture_payloads} onChange={(x) => set({ capture_payloads: x })} /><div className="mt-3 max-w-xs"><NumberField label="Keep runs for (days)" min={1} max={3650} value={v.retention_days} onChange={(x) => set({ retention_days: x ?? 90 })} hint="Pinned runs and benchmark results are kept" /></div>
        {can(...LEAD) && <div className="mt-4"><Button small busy={busy} onClick={() => void run(async () => setPurge((await api.get<{ would_delete: number }>(p("/retention"))).would_delete), (e) => toast(e, "crimson"))}>Check what is past the limit</Button></div>}</Panel>
      <Panel title="Removed before storage" note="Known formats of API keys, tokens and passwords are always removed."><Toggle label="Email addresses" checked={v.redaction.emails} onChange={(x) => redaction({ emails: x })} /><Toggle label="Phone numbers" checked={v.redaction.phones} onChange={(x) => redaction({ phones: x })} /><Toggle label="Payment card numbers" checked={v.redaction.cards} onChange={(x) => redaction({ cards: x })} />
        <div className="mt-3"><Field label="Your own patterns" required={false} hint="One regular expression per line">{(f) => <Textarea {...f} rows={3} className="font-mono !text-[13px]" value={v.redaction.custom_patterns.join("\n")} onChange={(e) => redaction({ custom_patterns: e.target.value.split("\n").filter(Boolean) })} />}</Field></div>
        <div className="mt-5 grid gap-4 border-t border-line pt-4 lg:grid-cols-2"><div className="space-y-3"><Field label="Try the rules">{(f) => <Textarea {...f} rows={3} value={sample} onChange={(e) => setSample(e.target.value)} />}</Field><Button small busy={busy} onClick={() => void run(async () => setResult((await api.post<{ result: string }>(p("/redaction/test"), { text: sample, redaction: v.redaction })).result), (e) => toast(e, "crimson"))}>Test</Button></div>{result !== null && <Code title="What would be stored" text={result} />}</div>
        <p className="mt-4 text-[13px] text-mute">Rules find known shapes. They cannot find every secret or name, so do not rely on them alone.</p></Panel>
      <Confirm open={purge !== null} onClose={() => setPurge(null)} title={`${integer(purge ?? 0)} runs are past the limit`} action="Delete them now" onConfirm={async () => { const { deleted } = await api.post<{ deleted: number }>(p("/retention/apply")); toast(`${deleted} runs deleted`); }}><p>They are also removed automatically every hour, using the saved setting. Deleting cannot be undone.</p></Confirm>
    </div>
  );
}

function Limits({ d, change }: { d: Draft; change: Change }) {
  const v = d.settings.execution;
  const set = (key: keyof typeof v, fallback: number | null = 0) => (x: number | null) => change((o) => ({ ...o, settings: { ...o.settings, execution: { ...o.settings.execution, [key]: x ?? fallback } } }));
  return (
    <div className="space-y-4">
      <Panel title="Agent runs"><div className="grid gap-5 sm:grid-cols-2 lg:grid-cols-3"><NumberField label="Runs at once" min={1} max={16} value={v.max_concurrency} onChange={set("max_concurrency", 1)} hint="Also caps requests at once in a model evaluation" /><NumberField label="Most runs in one benchmark" min={1} max={20000} value={v.max_benchmark_runs} onChange={set("max_benchmark_runs", 1)} /><NumberField label="Warn when monthly cost passes ($)" optional min={0} step={1} value={v.monthly_cost_alert_usd} onChange={set("monthly_cost_alert_usd", null)} hint="A notice only. It does not stop runs." /></div><div className="mt-4"><Toggle label="Only evaluate on checked data" hint="A dataset version needs a verdict from a quality gate before a benchmark or model evaluation can use it. Data that a gate blocked never runs, whatever this says." checked={v.require_verdict} onChange={(on) => change((o) => ({ ...o, settings: { ...o.settings, execution: { ...o.settings.execution, require_verdict: on } } }))} /></div></Panel>
      <Panel title="Model evaluations" note="An evaluation stops before it passes a limit, and can be resumed."><div className="grid gap-5 sm:grid-cols-2 lg:grid-cols-4"><NumberField label="Most cost per evaluation ($)" min={0} step={0.5} value={v.max_eval_cost_usd} onChange={set("max_eval_cost_usd")} /><NumberField label="Most tokens per evaluation" min={1} max={1_000_000_000} value={v.max_eval_tokens} onChange={set("max_eval_tokens", 1)} /><NumberField label="Most requests per start" min={1} max={100000} value={v.max_eval_requests} onChange={set("max_eval_requests", 1)} /><NumberField label="Evaluations at once" min={1} max={8} value={v.max_concurrent_evaluations} onChange={set("max_concurrent_evaluations", 1)} /><NumberField label="Time limit per request (s)" min={1} max={600} value={v.eval_timeout_s} onChange={set("eval_timeout_s", 1)} /><NumberField label="Retries per request" min={0} max={6} value={v.eval_max_retries} onChange={set("eval_max_retries")} /><NumberField label="Ask first above ($)" min={0} step={0.1} value={v.authorize_above_usd} onChange={set("authorize_above_usd")} hint="Evaluations that could cost more need a person's go-ahead" /></div></Panel>
    </div>
  );
}

function Notifications({ d, change }: { d: Draft; change: Change }) {
  const { p } = useSession();
  const feed = useApi<{ kinds: Record<string, string> }>(p("/notifications"));
  return <Panel title="Tell this project's members when" note="Shown under the bell. AgentOps sends no email. Use webhooks to reach other tools."><Async resource={feed}>{(f) => <div className="divide-y divide-line">{Object.entries(f.kinds).map(([k, label]) => <Toggle key={k} label={label} checked={d.settings.notifications[k] ?? true} onChange={(x) => change((o) => ({ ...o, settings: { ...o.settings, notifications: { ...o.settings.notifications, [k]: x } } }))} />)}</div>}</Async></Panel>;
}

function Security() {
  const toast = useToast();
  const { busy, run } = useAction();
  const { project, can, p, refresh } = useSession();
  const sessions = useApi<{ id: string; user_agent: string; created_at: string; last_seen_at: string; current: boolean }[]>("/auth/sessions");
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [removing, setRemoving] = useState(false);
  return (
    <div className="space-y-4">
      <Panel title="Password"><form className="grid items-start gap-4 sm:grid-cols-2 lg:grid-cols-[1fr_1fr_auto]" onSubmit={(e) => { e.preventDefault(); setError(null); void run(async () => { await api.post("/auth/password", { current, new: next }); setCurrent(""); setNext(""); toast("Password changed. Other sessions were signed out."); await sessions.reload(); }, setError); }}><Field label="Current password">{(f) => <Input {...f} type="password" autoComplete="current-password" required value={current} onChange={(e) => setCurrent(e.target.value)} />}</Field><Field label="New password" hint="At least 10 characters">{(f) => <Input {...f} type="password" autoComplete="new-password" required minLength={10} value={next} onChange={(e) => setNext(e.target.value)} />}</Field><Button type="submit" className="sm:mt-[26px]" busy={busy} disabled={!current || next.length < 10}>Change password</Button></form>{error && <div className="mt-4"><Notice tone="crimson">{error}</Notice></div>}</Panel>
      <Async resource={sessions}>{(rows) => <Panel flush title="Where you are signed in"><Table caption="Sessions" rows={rows} rowKey={(s) => s.id} columns={[{ key: "u", header: "Browser", cell: (s) => <span className="flex items-center gap-2"><span title={s.user_agent}>{browserName(s.user_agent)}</span>{s.current && <Badge tone="mint">This one</Badge>}</span> }, { key: "s", header: "Signed in", hide: "sm", cell: (s) => <span className="text-mute">{dateTime(s.created_at)}</span> }, { key: "l", header: "Last seen", cell: (s) => <span className="text-mute">{ago(s.last_seen_at)}</span> }, { key: "x", header: "Action", cell: (s) => (s.current ? null : <Button small variant="ghost" busy={busy} onClick={() => void run(async () => { await api.delete(`/auth/sessions/${s.id}`); toast("Signed out"); await sessions.reload(); }, (e) => toast(e, "crimson"))}>Sign out</Button>) }]} /></Panel>}</Async>
      {can(...LEAD) && <Panel title="Delete this project"><div className="flex flex-wrap items-center justify-between gap-4"><p className="max-w-xl text-sm text-soft">Agents, runs, datasets, evaluations, credentials and keys are all removed.</p><Button variant="danger" onClick={() => setRemoving(true)}>Delete project</Button></div></Panel>}
      <Confirm open={removing} onClose={() => setRemoving(false)} title="Delete this project?" action="Delete project" phrase={project.name} onConfirm={async () => { await api.post(p("/delete"), { confirm: project.name }); toast("Project deleted"); await refresh(); }}><p>Everything in it is deleted for everyone. This cannot be undone.</p></Confirm>
    </div>
  );
}

const LOOKS = { theme: { label: "Theme", options: { neon: "Neon: glowing frame and planet", dim: "Dim: the same colours with little glow" } }, motion: { label: "Motion", options: { system: "Follow my device", full: "Full", reduced: "Reduced" } }, density: { label: "Table rows", options: { comfortable: "Comfortable", compact: "Compact" } } } as const;
const DEFAULT_LOOK = { theme: "neon", motion: "system", density: "comfortable" };

function Appearance() {
  const { user, refresh } = useSession();
  const toast = useToast();
  const { busy, run } = useAction();
  const saved = { ...DEFAULT_LOOK, ...user.preferences };
  const [look, setLook] = useState<Record<string, string>>(saved);
  const [name, setName] = useState(user.name);
  const [error, setError] = useState<string | null>(null);
  const pick = (n: Record<string, string>) => { setLook(n); applyPreferences(n as User["preferences"]); }; // a live preview
  const dirty = name !== user.name || Object.keys(LOOKS).some((k) => look[k] !== saved[k as keyof typeof saved]);
  useUnsavedWarning(dirty);
  return (
    <>
      <Panel title="Yours only" note="These follow your account, not the project." actions={<Button small variant="ghost" onClick={() => pick(DEFAULT_LOOK)}>Use defaults</Button>}>
        <div className="grid gap-5 sm:grid-cols-2"><Field label="Your name">{(f) => <Input {...f} maxLength={120} value={name} onChange={(e) => setName(e.target.value)} />}</Field>{Object.entries(LOOKS).map(([k, s]) => <Field key={k} label={s.label}>{(f) => <Select {...f} value={look[k]} onChange={(e) => pick({ ...look, [k]: e.target.value })}>{Object.entries(s.options).map(([v, l]) => <option key={v} value={v}>{l}</option>)}</Select>}</Field>)}</div>
      </Panel>
      <SaveBar dirty={dirty} busy={busy} error={error} onCancel={() => { setName(user.name); pick(saved); }} onSave={() => void run(async () => { await api.patch("/auth/me", { name, theme: look.theme, motion: look.motion, density: look.density }); await refresh(); toast("Saved"); }, setError)} />
    </>
  );
}

const PROJECT_TABS = ["general", "privacy", "performance", "notifications"];

function ProjectForm({ project, tab, reload }: { project: Project; tab: string; reload: () => void }) {
  const { p, can, refresh } = useSession();
  const toast = useToast();
  const { busy, run } = useAction();
  const initial: Draft = { name: project.name, description: project.description, settings: project.settings };
  const [d, setD] = useState<Draft>(initial);
  const [error, setError] = useState<string | null>(null);
  const dirty = JSON.stringify(d) !== JSON.stringify(initial);
  useUnsavedWarning(dirty);
  const lead = can(...LEAD);
  const save = () => run(async () => { setError(null); await api.patch(p(), d); toast("Saved"); await refresh(); reload(); }, setError);
  return (
    <>
      {!lead && <div className="mb-4"><Notice tone="gold">Only owners and administrators can change these.</Notice></div>}
      <fieldset disabled={!lead} className="contents">
        {tab === "general" && <General d={d} change={setD} project={project} />}{tab === "privacy" && <Privacy d={d} change={setD} />}{tab === "performance" && <Limits d={d} change={setD} />}{tab === "notifications" && <Notifications d={d} change={setD} />}
      </fieldset>
      <SaveBar dirty={dirty && lead} busy={busy} error={error} onCancel={() => { setD(initial); setError(null); }} onSave={save} />
    </>
  );
}

export default function SettingsPage() {
  const { p } = useSession();
  const [f, set] = useQueryState({ tab: "general" });
  const project = useApi<Project>(p());
  return (
    <>
      <PageHeader title="Settings" subtitle="This project, and your own account" />
      <div className="mb-4"><Tabs label="Settings sections" value={f.tab} onChange={(tab) => set({ tab })} items={[{ id: "general", label: "General" }, { id: "privacy", label: "Privacy" }, { id: "performance", label: "Limits" }, { id: "notifications", label: "Notifications" }, { id: "security", label: "Security" }, { id: "appearance", label: "Appearance" }]} /></div>
      {PROJECT_TABS.includes(f.tab) && <Async resource={project}>{(d) => <ProjectForm key={JSON.stringify(d.settings) + d.name + d.description} project={d} tab={f.tab} reload={() => void project.reload()} />}</Async>}
      {f.tab === "security" && <Security />}{f.tab === "appearance" && <Appearance />}
    </>
  );
}
