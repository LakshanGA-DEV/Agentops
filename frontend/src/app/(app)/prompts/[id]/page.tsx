"use client";

import { Pencil, RotateCcw } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useState } from "react";
import { PromptEditor, type PromptDraft } from "@/components/prompt-form";
import { PageHeader } from "@/components/shell";
import { Async, Badge, Button, Code, cx, Field, Notice, Panel, Select, Table, Tabs, useToast } from "@/components/ui";
import { api } from "@/lib/api";
import { diffLines } from "@/lib/diff";
import { dateTime, duration, integer, percent } from "@/lib/format";
import { useAction, useApi, useQueryState, useUnsavedWarning } from "@/lib/hooks";
import { BUILD, useSession } from "@/lib/session";
import type { PromptDetail } from "@/lib/types";

function Compare({ prompt }: { prompt: PromptDetail }) {
  const [a, setA] = useState(prompt.versions[1]?.id ?? prompt.versions[0]!.id);
  const [b, setB] = useState(prompt.versions[0]!.id);
  const left = prompt.versions.find((v) => v.id === a)!;
  const right = prompt.versions.find((v) => v.id === b)!;
  const lines = diffLines(left.template, right.template);
  const pick = (label: string, value: string, set: (v: string) => void) => <Field label={label}>{(f) => <Select {...f} value={value} onChange={(e) => set(e.target.value)}>{prompt.versions.map((v) => <option key={v.id} value={v.id}>Version {v.number}: {v.note || "no note"}</option>)}</Select>}</Field>;
  const both = left.stats && right.stats;
  return (
    <Panel title="Compare versions">
      <div className="grid gap-4 sm:grid-cols-2">{pick("Before", a, setA)}{pick("After", b, setB)}</div>
      <div className="mt-5 overflow-x-auto rounded-md border border-line bg-[#07060d] py-2 font-mono text-[12.5px]" role="region" aria-label="Changed lines" tabIndex={0}>
        {lines.map((l, i) => <p key={i} className={cx("px-3 whitespace-pre-wrap", l.kind === "added" && "bg-mint/10 text-mint", l.kind === "removed" && "bg-crimson/12 text-[#ff8b98]", l.kind === "same" && "text-soft")}><span className="mr-2 inline-block w-3 select-none" aria-label={l.kind === "added" ? "Added" : l.kind === "removed" ? "Removed" : undefined}>{l.kind === "added" ? "+" : l.kind === "removed" ? "−" : " "}</span>{l.text || " "}</p>)}
      </div>
      <div className="mt-5"><Table caption="Results by version" rows={[left, right]} rowKey={(v) => v.id + (v === left ? "a" : "b")} columns={[{ key: "v", header: "Version", cell: (v) => v.number }, { key: "r", header: "Runs", align: "right", cell: (v) => integer(v.stats?.runs ?? 0) }, { key: "s", header: "Success", align: "right", cell: (v) => percent(v.stats?.success_rate) }, { key: "i", header: "95% interval", align: "right", cell: (v) => (v.stats?.success_interval ? `${percent(v.stats.success_interval[0], 0)} to ${percent(v.stats.success_interval[1], 0)}` : "n/a") }, { key: "l", header: "P50 time", align: "right", cell: (v) => duration(v.stats?.latency_p50_ms) }]} /></div>
      <div className="mt-4"><Notice tone={both ? "gold" : "azure"}>{both ? "These runs may have had different tasks and models, so the wording may not be the cause. Use a benchmark to be sure." : "At least one of these versions has not been used in a run, so there is nothing to compare yet."}</Notice></div>
    </Panel>
  );
}

export default function PromptPage() {
  const { id } = useParams<{ id: string }>();
  const { p, can } = useSession();
  const toast = useToast();
  const { busy, run } = useAction();
  const [f, set] = useQueryState({ tab: "current" });
  const [draft, setDraft] = useState<PromptDraft | null>(null);
  const [error, setError] = useState<string | null>(null);
  useUnsavedWarning(draft !== null);
  const prompt = useApi<PromptDetail>(p(`/prompts/${id}`));
  const d = prompt.data;
  const current = d?.versions.find((v) => v.current);
  const save = () => run(async () => { await api.post(p(`/prompts/${id}/versions`), draft); toast("Saved as a new version"); setDraft(null); await prompt.reload(); }, setError);
  const back = (versionId: string, n: number) => run(async () => { await api.post(p(`/prompts/${id}/versions/${versionId}/rollback`)); toast(`Version ${n} was copied to a new current version`); await prompt.reload(); }, (e) => toast(e, "crimson"));
  return (
    <>
      <PageHeader back={{ href: "/prompts", label: "Prompts" }} title={d?.name ?? "Prompt"} subtitle={d?.description} actions={current && can(...BUILD) && !draft && <Button icon={Pencil} onClick={() => { setError(null); setDraft({ template: current.template, variables: current.variables, model_hint: current.model_hint, note: "" }); }}>New version</Button>} />
      <Async resource={prompt}>
        {(data) => draft ? <PromptEditor value={draft} onChange={setDraft}>{error && <Notice tone="crimson">{error}</Notice>}<div className="flex justify-end gap-2"><Button onClick={() => setDraft(null)}>Cancel</Button><Button variant="primary" busy={busy} onClick={save}>Save new version</Button></div></PromptEditor> : (
          <div className="space-y-4">
            <Tabs label="Prompt sections" value={f.tab} onChange={(tab) => set({ tab })} items={[{ id: "current", label: "Current" }, { id: "compare", label: "Compare" }, { id: "versions", label: "Versions", count: data.versions.length }]} />
            {f.tab === "current" && current && <div className="grid items-start gap-4 xl:grid-cols-[minmax(0,1.5fr)_minmax(0,1fr)]"><Code title={`Version ${current.number}`} text={current.template} /><Panel title="Used by">{data.used_by.length ? <ul className="space-y-2 text-sm">{data.used_by.map((u) => <li key={u.agent_id} className="flex items-center justify-between gap-3"><Link href={`/agents/${u.agent_id}`} className="text-gold-hi hover:underline">{u.name}</Link><span className="flex items-center gap-2 text-[13px] text-mute">version {u.prompt_version}{u.prompt_version !== current.number && <Badge tone="gold">Older</Badge>}</span></li>)}</ul> : <p className="text-sm text-soft">No agent uses this prompt.</p>}<p className="mt-4 text-[13px] text-mute">Agents keep the version they are linked to. A new version reaches an agent only when you change the agent.</p>{Object.keys(current.variables).length > 0 && <div className="mt-4"><Code title="Values" text={JSON.stringify(current.variables, null, 2)} /></div>}</Panel></div>}
            {f.tab === "compare" && <Compare key={data.versions.length} prompt={data} />}
            {f.tab === "versions" && <Panel flush><Table caption="Prompt versions" rows={data.versions} rowKey={(v) => v.id} columns={[{ key: "n", header: "Version", cell: (v) => <span className="flex items-center gap-2 font-medium">{v.number}{v.current && <Badge tone="gold">Current</Badge>}</span> }, { key: "o", header: "Note", cell: (v) => <span className="text-soft">{v.note}</span> }, { key: "r", header: "Runs", align: "right", cell: (v) => integer(v.stats?.runs ?? 0) }, { key: "s", header: "Success", align: "right", cell: (v) => percent(v.stats?.success_rate) }, { key: "d", header: "Created", hide: "sm", cell: (v) => <span className="text-mute">{dateTime(v.created_at)}</span> }, { key: "x", header: "Action", cell: (v) => (!v.current && can(...BUILD) ? <Button small variant="ghost" icon={RotateCcw} busy={busy} onClick={() => back(v.id, v.number)}>Roll back to this</Button> : null) }]} /></Panel>}
          </div>
        )}
      </Async>
    </>
  );
}
