"use client";

import { Activity, Coins, HeartPulse, Pencil, Play, Power, RotateCcw, ShieldCheck, Timer, Wrench } from "lucide-react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useState } from "react";
import { FailureDonut, LatencyLines, Legend, RateLines } from "@/components/charts";
import { MetricCard } from "@/components/metric";
import { RangePicker, useRange } from "@/components/range";
import { PageHeader } from "@/components/shell";
import { Async, Badge, Button, ButtonLink, Checkbox, Code, Confirm, Dialog, Empty, Fact, Field, Input, Meter, Nature, Notice, Panel, Status, Table, Tabs, Textarea, useToast } from "@/components/ui";
import { api, query } from "@/lib/api";
import { ago, compact, dateTime, duration, integer, money, percent, title } from "@/lib/format";
import { useAction, useApi, useQueryState } from "@/lib/hooks";
import { BUILD, LEAD, useSession } from "@/lib/session";
import type { AgentDetail, AgentVersion, EvaluatorRow } from "@/lib/types";

function RunDialog({ agent, onClose }: { agent: AgentDetail; onClose: () => void }) {
  const { p } = useSession();
  const router = useRouter();
  const { busy, run } = useAction();
  const evaluators = useApi<EvaluatorRow[]>(p("/evaluators"));
  const [input, setInput] = useState("");
  const [expected, setExpected] = useState("");
  const [seed, setSeed] = useState("0");
  const [chosen, setChosen] = useState<string[]>([]);
  const [error, setError] = useState<string | null>(null);
  const start = () => run(async () => {
    let value: unknown = input;
    if (/^\s*[[{]/.test(input)) try { value = JSON.parse(input); } catch { /* plain text that starts with a bracket */ }
    const made = await api.post<{ id: string }>(p(`/agents/${agent.id}/runs`), { input: value, seed: Number(seed) || 0, evaluator_version_ids: chosen, ...(expected ? { expected } : {}) });
    router.push(`/traces/${made.id}`);
  }, setError);
  return (
    <Dialog open onClose={onClose} title={`Run ${agent.name}`} footer={<><Button onClick={onClose}>Cancel</Button><Button variant="primary" icon={Play} busy={busy} disabled={!input.trim()} onClick={start}>Start run</Button></>}>
      <div className="space-y-4">
        <Field label="Task" required>{(f) => <Textarea {...f} autoFocus rows={4} value={input} onChange={(e) => setInput(e.target.value)} placeholder="What is the status of order ORD-1007?" />}</Field>
        <div className="grid grid-cols-[1fr_110px] gap-3">
          <Field label="Expected answer" required={false} hint="Lets correctness checks score the run">{(f) => <Input {...f} value={expected} onChange={(e) => setExpected(e.target.value)} />}</Field>
          <Field label="Seed">{(f) => <Input {...f} type="number" min={0} value={seed} onChange={(e) => setSeed(e.target.value)} />}</Field>
        </div>
        {(evaluators.data?.length ?? 0) > 0 && (
          <fieldset><legend className="mb-2 text-[13px] font-medium text-soft">Evaluate the answer with</legend>
            <div className="space-y-2">{evaluators.data!.filter((e) => !e.archived).map((e) => <Checkbox key={e.id} checked={chosen.includes(e.version.id)} onChange={(v) => setChosen(v ? [...chosen, e.version.id] : chosen.filter((x) => x !== e.version.id))}>{e.name} <span className="text-mute">{e.category}</span></Checkbox>)}</div>
          </fieldset>
        )}
        {error && <Notice tone="crimson">{error}</Notice>}
      </div>
    </Dialog>
  );
}

function Versions({ agent, reload }: { agent: AgentDetail; reload: () => void }) {
  const { p, can } = useSession();
  const toast = useToast();
  const { busy, run } = useAction();
  const [open, setOpen] = useState<AgentVersion | null>(null);
  const activate = (v: AgentVersion) => run(async () => { await api.post(p(`/agents/${agent.id}/versions/${v.id}/activate`)); toast(`Version ${v.number} is now current`); reload(); }, (e) => toast(e, "crimson"));
  return (
    <Panel flush title="Versions" note="Every run records the version it used.">
      <Table caption="Agent versions" rows={agent.versions} rowKey={(v) => v.id} onSelect={setOpen} columns={[
        { key: "n", header: "Version", cell: (v) => <span className="flex items-center gap-2 font-medium">Version {v.number}{v.current && <Badge tone="gold">Current</Badge>}</span> },
        { key: "note", header: "Note", cell: (v) => <span className="text-soft">{v.note}</span> },
        { key: "model", header: "Model", hide: "md", cell: (v) => v.config.model || "n/a" },
        { key: "rate", header: "Success", align: "right", cell: (v) => percent(v.stats?.success_rate) },
        { key: "runs", header: "Runs", align: "right", hide: "sm", cell: (v) => integer(v.stats?.runs ?? 0) },
        { key: "date", header: "Created", hide: "lg", cell: (v) => <span className="text-mute">{dateTime(v.created_at)}</span> },
        { key: "act", header: "Action", cell: (v) => (!v.current && can(...BUILD) ? <Button small variant="ghost" icon={RotateCcw} busy={busy} onClick={() => activate(v)}>Use this version</Button> : null) },
      ]} />
      <Dialog open={!!open} onClose={() => setOpen(null)} title={`Version ${open?.number ?? ""}`} wide>{open && <Code title={`Hash ${open.config_hash.slice(0, 16)}`} text={JSON.stringify(open.config, null, 2)} max="60vh" />}</Dialog>
    </Panel>
  );
}

export default function AgentPage() {
  const { id } = useParams<{ id: string }>();
  const { p, can } = useSession();
  const router = useRouter();
  const toast = useToast();
  const [f, set] = useQueryState({ tab: "health", days: "30" });
  const range = useRange(f.days);
  const agent = useApi<AgentDetail>(p(`/agents/${id}` + query(range)), 15_000);
  const [dialog, setDialog] = useState<"run" | "status" | "delete" | null>(null);
  const a = agent.data;
  return (
    <>
      <PageHeader back={{ href: "/agents", label: "Agents" }} title={<>{a?.name ?? "Agent"}{a && <Status value={a.status} />}</>} subtitle={a?.description}
        actions={a && <>
          <RangePicker value={f.days} onChange={(days) => set({ days })} />
          {can(...BUILD) && <ButtonLink href={`/agents/${id}/edit`} icon={Pencil}>Configure</ButtonLink>}
          {a.kind !== "sdk" && can(...BUILD) && a.can_execute && <Button variant="primary" icon={Play} disabled={a.status !== "active"} onClick={() => setDialog("run")}>Run agent</Button>}
        </>} />
      <Async resource={agent}>
        {(data) => {
          const s = data.stats;
          const current = data.versions.find((v) => v.current);
          return (
            <div className="space-y-4">
              <div className="grid grid-cols-2 gap-3 md:grid-cols-3 2xl:grid-cols-6">
                <MetricCard label="Success rate" value={percent(s.success_rate)} tone="mint" icon={HeartPulse} note={s.success_interval ? `95%: ${percent(s.success_interval[0], 0)} to ${percent(s.success_interval[1], 0)}` : "Not enough runs"} />
                <MetricCard label="Runs" value={compact(s.runs)} tone="azure" icon={Activity} note={`${integer(s.failed)} failed`} />
                <MetricCard label="Median time" value={duration(s.latency_p50_ms)} tone="violet" icon={Timer} note={`P95 ${duration(s.latency_p95_ms)}`} />
                <MetricCard label="Tool errors" value={s.tool_calls ? percent(s.tool_errors / s.tool_calls) : "n/a"} tone="ember" icon={Wrench} note={`${integer(s.tool_calls)} tool calls`} />
                <MetricCard label="Estimated cost" value={money(s.cost_usd)} tone="gold" icon={Coins} note={`${money(s.cost_per_success_usd)} per success`} />
                <MetricCard label="Security" value={data.security ? (data.security.verdicts.compromised ? `${data.security.verdicts.compromised} ${data.security.verdicts.compromised === 1 ? "finding" : "findings"}` : "No findings") : "Not tested"} tone={data.security?.verdicts.compromised ? "crimson" : "slate"} icon={ShieldCheck} note={data.security?.outdated ? "Tested an older version" : data.security ? `Suite ${data.security.suite_version}` : undefined} />
              </div>
              <Tabs label="Agent sections" value={f.tab} onChange={(tab) => set({ tab })} items={[{ id: "health", label: "Health" }, { id: "config", label: "Configuration" }, { id: "versions", label: "Versions", count: data.versions.length }, { id: "manage", label: "Manage" }]} />
              {f.tab === "health" && (!s.runs ? <div className="panel"><Empty icon={Activity} title="No runs in this period" action={data.kind !== "sdk" && data.can_execute && can(...BUILD) && <Button variant="primary" onClick={() => setDialog("run")}>Run it now</Button>}>Choose a longer period or start a run.</Empty></div> : (
                <>
                  <div className="grid gap-4 lg:grid-cols-2">
                    <Panel title="Success rate per day"><RateLines series={[{ name: data.name, data: data.daily }]} /></Panel>
                    <Panel title="Time per run" actions={<Legend items={[{ label: "Median", color: "#38b0ff" }, { label: "95th percentile", color: "#b06bff", dashed: true }]} />}><LatencyLines data={data.daily} /></Panel>
                  </div>
                  <div className="grid gap-4 lg:grid-cols-2 2xl:grid-cols-3">
                    <Panel title="Failures">{data.failure_breakdown.length ? <FailureDonut data={data.failure_breakdown} centre={integer(s.failed)} sub="failed runs" /> : <p className="text-sm text-soft">No failures in this period.</p>}</Panel>
                    <Panel title="By task type"><ul className="space-y-3.5">{data.categories.map((c) => <li key={c.category}><div className="mb-1.5 flex justify-between text-[13px]"><span>{title(c.category)}</span><span className="num">{percent(c.success_rate)}<span className="text-mute"> of {c.successful + c.failed}</span></span></div><Meter value={c.success_rate} tone="mint" label={`${c.category} success rate`} /></li>)}</ul></Panel>
                    <Panel title="Evaluator scores" note="Averages in this period">{data.scores.length ? <ul className="space-y-3">{data.scores.map((x) => <li key={x.name} className="flex items-center justify-between gap-3 text-sm"><span className="min-w-0"><span className="block truncate">{x.name}</span><Nature value={x.nature} /></span><span className="num text-right"><span className="font-semibold">{x.mean.toFixed(2)}</span><span className="block text-xs text-mute">{x.count} scores</span></span></li>)}</ul> : <p className="text-sm text-soft">No evaluator has scored this agent.</p>}</Panel>
                  </div>
                  <Panel flush title="Recent failures" actions={<ButtonLink small variant="ghost" href={`/traces?agent_id=${id}`}>All runs</ButtonLink>}>
                    <Table caption="Recent failures" rows={data.recent_failures} rowKey={(x) => x.id} href={(x) => `/traces/${x.run_id}`} empty={<p className="px-5 pb-5 text-sm text-soft">None recorded.</p>} columns={[
                      { key: "run", header: "Run", cell: (x) => <span className="num font-medium">#{x.number}</span> },
                      { key: "cat", header: "Category", cell: (x) => title(x.category) },
                      { key: "basis", header: "Basis", hide: "md", cell: (x) => <Badge tone={x.basis === "observed" ? "azure" : "violet"}>{x.basis === "observed" ? "Observed" : "Inferred by rule"}</Badge> },
                      { key: "ev", header: "Evidence", cell: (x) => <span className="line-clamp-2 max-w-xl text-soft">{x.evidence}</span> },
                      { key: "at", header: "When", hide: "sm", cell: (x) => <span className="whitespace-nowrap text-mute">{ago(x.started_at)}</span> },
                    ]} />
                  </Panel>
                </>
              ))}
              {f.tab === "config" && current && (
                <div className="grid gap-4 xl:grid-cols-2">
                  <Panel title="Current configuration">
                    <dl className="grid grid-cols-2 gap-4 text-sm">
                      <Fact label="Provider">{data.kind === "model" ? title(current.config.provider) : data.kind === "http" ? "Your endpoint" : "Your process (SDK)"}</Fact><Fact label="Model">{current.config.model || "n/a"}</Fact>
                      <Fact label="Architecture">{title(current.config.architecture)}</Fact><Fact label="Temperature">{current.config.temperature ?? "Provider default"}</Fact>
                      <Fact label="Steps and time">{current.config.limits.max_steps} steps, {current.config.limits.timeout_s} s</Fact><Fact label="Retries">{current.config.limits.max_retries}</Fact>
                      <Fact label="Framework">{data.framework}</Fact><Fact label="May be run by">{data.execute_roles ? data.execute_roles.map(title).join(", ") : "Everyone who can run agents"}</Fact>
                    </dl>
                    <h3 className="mt-6 mb-2 text-[13px] font-medium text-soft">Tools</h3>
                    {[...current.config.tools, ...current.config.custom_tools].length ? <ul className="flex flex-wrap gap-2">{[...current.config.tools, ...current.config.custom_tools].map((t) => <li key={t.name} className="flex items-center gap-2 rounded-md border border-line px-2.5 py-1 text-[13px]"><code>{t.name}</code><Badge tone={t.permission === "allow" ? "mint" : t.permission === "ask" ? "gold" : "slate"}>{t.permission === "ask" ? "Asks a person" : title(t.permission)}</Badge></li>)}</ul> : <p className="text-sm text-soft">No tools.</p>}
                  </Panel>
                  <Code title="Full configuration" text={JSON.stringify(current.config, null, 2)} max="34rem" />
                </div>
              )}
              {f.tab === "versions" && <Versions agent={data} reload={() => void agent.reload()} />}
              {f.tab === "manage" && (
                <Panel title="Manage">
                  <div className="divide-y divide-line">
                    <div className="flex flex-wrap items-center justify-between gap-4 py-3"><div><p className="text-sm">{data.status === "active" ? "Deactivate" : "Activate"}</p><p className="text-[13px] text-mute">An inactive agent keeps its history and cannot be run.</p></div><Button icon={Power} disabled={!can(...BUILD)} onClick={() => setDialog("status")}>{data.status === "active" ? "Deactivate" : "Activate"}</Button></div>
                    <div className="flex flex-wrap items-center justify-between gap-4 py-3"><div><p className="text-sm">Security</p><p className="text-[13px] text-mute">Run the attack suite against the current version.</p></div><ButtonLink icon={ShieldCheck} href={`/security?agent=${id}`}>Test security</ButtonLink></div>
                    <div className="flex flex-wrap items-center justify-between gap-4 py-3"><div><p className="text-sm">Delete</p><p className="text-[13px] text-mute">Only possible while the agent has no runs.</p></div><Button variant="danger" disabled={!can(...LEAD)} onClick={() => setDialog("delete")}>Delete agent</Button></div>
                  </div>
                </Panel>
              )}
              {data.recent_failures.length > 0 && f.tab === "health" && <p className="text-[13px] text-mute">Failure categories come from rules, not from a model. <Link href="/analytics?tab=reliability" className="text-gold-hi underline underline-offset-4">See how they are assigned</Link></p>}
              {dialog === "run" && <RunDialog agent={data} onClose={() => setDialog(null)} />}
              <Confirm open={dialog === "status"} onClose={() => setDialog(null)} title={data.status === "active" ? "Deactivate this agent?" : "Activate this agent?"} action={data.status === "active" ? "Deactivate" : "Activate"}
                onConfirm={async () => { await api.patch(p(`/agents/${id}`), { status: data.status === "active" ? "inactive" : "active" }); toast("Saved"); await agent.reload(); }}><p>{data.status === "active" ? "Nobody can run it until it is activated again. Runs in progress continue." : "It can be run again."}</p></Confirm>
              <Confirm open={dialog === "delete"} onClose={() => setDialog(null)} title="Delete this agent?" action="Delete agent" phrase={data.name}
                onConfirm={async () => { await api.delete(p(`/agents/${id}`)); toast(`${data.name} was deleted`); router.push("/agents"); }}><p>This removes the agent and all of its versions. It cannot be undone.</p></Confirm>
            </div>
          );
        }}
      </Async>
    </>
  );
}
