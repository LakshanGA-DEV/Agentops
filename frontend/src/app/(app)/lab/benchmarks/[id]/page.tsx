"use client";

import { FlaskConical, Pencil, Plus, Trash2 } from "lucide-react";
import { useParams } from "next/navigation";
import { useState } from "react";
import { NumberField } from "@/components/inputs";
import { IntegrityPanel } from "@/components/lab-parts";
import { PageHeader } from "@/components/shell";
import { Async, Badge, Button, ButtonLink, Code, Dialog, Empty, Fact, Field, IconButton, Input, Notice, Panel, Select, Table, Tabs, Textarea, useToast } from "@/components/ui";
import { api } from "@/lib/api";
import { duration, integer, percent, pretty, title } from "@/lib/format";
import { useAction, useApi, useQueryState } from "@/lib/hooks";
import { BUILD, useSession } from "@/lib/session";
import type { LabBenchmark, LabCatalogue, LabGovernance } from "@/lib/types";

interface Preview { key: string; category: string; system: string; text: string; turns: number; images: string[]; expected: unknown; scoring: string }
type Criteria = NonNullable<LabGovernance["acceptance"]>;

function GovernanceDialog({ b, capabilities, onClose, onSaved }: { b: LabBenchmark; capabilities: LabCatalogue["capabilities"]; onClose: () => void; onSaved: () => void }) {
  const { p } = useSession();
  const { busy, run } = useAction();
  const g = b.governance;
  const [f, setF] = useState({ capability: g.capability ?? "", objective: g.objective ?? "", scoring: g.scoring ?? "", source: g.source ?? "", source_url: g.source_url ?? "", license: g.license ?? "", split: g.split ?? "test", task: g.task ?? "", protocol: g.protocol ?? "", contamination: g.contamination ?? "" });
  const [limits, setLimits] = useState((g.limitations ?? []).join("\n"));
  const [refs, setRefs] = useState(g.references ?? []);
  const [error, setError] = useState<string | null>(null);
  const save = () => run(async () => { await api.patch(p(`/lab/benchmarks/${b.dataset_id}`), { ...f, capability: f.capability || null, limitations: limits.split("\n").filter(Boolean), references: refs }); onSaved(); }, setError);
  const text = (k: "objective" | "scoring" | "protocol" | "contamination", label: string) => <Field label={label} className="sm:col-span-2">{(x) => <Textarea {...x} rows={2} value={f[k]} onChange={(e) => setF({ ...f, [k]: e.target.value })} />}</Field>;
  return (
    <Dialog open wide onClose={onClose} title="Benchmark record" footer={<><Button onClick={onClose}>Cancel</Button><Button variant="primary" busy={busy} onClick={save}>Save</Button></>}>
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Capability">{(x) => <Select {...x} value={f.capability} onChange={(e) => setF({ ...f, capability: e.target.value })}><option value="">Choose</option>{Object.entries(capabilities).map(([k, v]) => <option key={k} value={k}>{v.name}</option>)}</Select>}</Field>
        <Field label="Split" hint="A holdout asks for confirmation before use">{(x) => <Select {...x} value={f.split} onChange={(e) => setF({ ...f, split: e.target.value as typeof f.split })}>{["train", "dev", "test", "holdout"].map((s) => <option key={s} value={s}>{title(s)}</option>)}</Select>}</Field>
        {text("objective", "What it checks")}{text("scoring", "How it is scored")}
        <Field label="Source">{(x) => <Input {...x} value={f.source} onChange={(e) => setF({ ...f, source: e.target.value })} />}</Field><Field label="Link">{(x) => <Input {...x} type="url" value={f.source_url} onChange={(e) => setF({ ...f, source_url: e.target.value })} />}</Field>
        <Field label="Licence">{(x) => <Input {...x} value={f.license} onChange={(e) => setF({ ...f, license: e.target.value })} />}</Field><Field label="Extra metrics" hint="Precision, recall and AUC, or MAE and RMSE">{(x) => <Select {...x} value={f.task} onChange={(e) => setF({ ...f, task: e.target.value as typeof f.task })}><option value="">None</option><option value="classification">Classification</option><option value="regression">Regression</option></Select>}</Field>
        {text("protocol", "Protocol")}{text("contamination", "Possible exposure in training data")}
        <Field label="Limitations" hint="One per line" className="sm:col-span-2">{(x) => <Textarea {...x} rows={3} value={limits} onChange={(e) => setLimits(e.target.value)} />}</Field>
        <fieldset className="sm:col-span-2"><legend className="mb-1 text-[13px] font-medium text-soft">Published figures</legend><p className="mb-3 text-[13px] text-mute">Shown next to your results for context. They are never used in a comparison, because the settings differ.</p>
          <div className="space-y-3">{refs.map((r, i) => <div key={i} className="grid gap-2 sm:grid-cols-[1fr_90px_1.4fr_1.4fr_36px]">{(["model", "value", "source_url", "conditions"] as const).map((k) => <Input key={k} aria-label={`${title(k)}, row ${i + 1}`} placeholder={title(k)} value={r[k]} onChange={(e) => setRefs(refs.map((x, n) => (n === i ? { ...x, [k]: e.target.value } : x)))} />)}<IconButton label={`Remove figure ${i + 1}`} icon={Trash2} onClick={() => setRefs(refs.filter((_, n) => n !== i))} /></div>)}<Button small icon={Plus} onClick={() => setRefs([...refs, { model: "", value: "", source_url: "", conditions: "" }])}>Add a figure</Button></div></fieldset>
        {error && <div className="sm:col-span-2"><Notice tone="crimson">{error}</Notice></div>}
      </div>
    </Dialog>
  );
}

function AcceptanceForm({ b, metrics, onSaved }: { b: LabBenchmark; metrics: LabCatalogue["acceptance_metrics"]; onSaved: () => void }) {
  const { p, can } = useSession();
  const toast = useToast();
  const { busy, run } = useAction();
  const old: Criteria = b.governance.acceptance ?? { version: 0, criteria: [], minimum_tasks: 30, max_failure_rate: 0.05 };
  const [rows, setRows] = useState(old.criteria);
  const [tasks, setTasks] = useState<number | null>(old.minimum_tasks);
  const [failures, setFailures] = useState<number | null>(old.max_failure_rate * 100);
  const [error, setError] = useState<string | null>(null);
  const build = can(...BUILD);
  const share = (metric: string) => metrics[metric]?.unit === "share";
  const change = (i: number, n: Partial<Criteria["criteria"][number]>) => setRows(rows.map((r, k) => (k === i ? { ...r, ...n } : r)));
  const save = () => run(async () => { setError(null); await api.put(p(`/lab/benchmarks/${b.dataset_id}/acceptance`), { criteria: rows, minimum_tasks: tasks ?? 30, max_failure_rate: (failures ?? 5) / 100 }); toast("Saved. New evaluations use this version."); onSaved(); }, setError);
  return (
    <Panel title={old.version ? `Acceptance criteria, version ${old.version}` : "Acceptance criteria"} note="Set them before you see results. Finished evaluations keep the version they used.">
      <fieldset disabled={!build} className="space-y-5">
        {rows.map((r, i) => <div key={i} className="grid items-start gap-3 sm:grid-cols-[200px_130px_1fr_36px]"><Field label="Metric">{(x) => <Select {...x} value={r.metric} onChange={(e) => change(i, { metric: e.target.value })}>{Object.entries(metrics).map(([k, v]) => <option key={k} value={k}>{v.name}</option>)}</Select>}</Field>
          <NumberField label={`${metrics[r.metric]?.direction === "min" ? "At least" : "At most"}${share(r.metric) ? " (%)" : metrics[r.metric]?.unit === "ms" ? " (ms)" : ""}`} min={0} step={share(r.metric) ? 1 : 0.01} value={share(r.metric) ? Math.round(r.threshold * 10000) / 100 : r.threshold} onChange={(v) => change(i, { threshold: share(r.metric) ? (v ?? 0) / 100 : (v ?? 0) })} />
          <Field label="Why this value" required>{(x) => <Input {...x} value={r.rationale} onChange={(e) => change(i, { rationale: e.target.value })} />}</Field><span className="sm:mt-6"><IconButton label={`Remove criterion ${i + 1}`} icon={Trash2} onClick={() => setRows(rows.filter((_, k) => k !== i))} /></span></div>)}
        {!rows.length && <p className="text-sm text-soft">Without criteria, results are shown but never called a pass.</p>}
        {build && <Button small icon={Plus} onClick={() => setRows([...rows, { metric: "success_rate", threshold: 0.9, rationale: "" }])}>Add a criterion</Button>}
        <div className="grid gap-4 border-t border-line pt-5 sm:grid-cols-2"><NumberField label="Fewest tasks for a verdict" min={1} value={tasks} onChange={setTasks} hint="Below this, the verdict is Not enough evidence" /><NumberField label="Most failed requests (%)" min={0} max={100} value={failures} onChange={setFailures} hint="Above this, there is no verdict" /></div>
        <p className="text-[13px] text-mute">A pass needs the whole 95% interval on the right side of the threshold. When the threshold lies inside the interval, the verdict is Not enough evidence.</p>
        {error && <Notice tone="crimson">{error}</Notice>}
        {build && <Button variant="primary" busy={busy} disabled={rows.some((r) => r.rationale.trim().length < 3)} onClick={save}>Save criteria</Button>}
      </fieldset>
    </Panel>
  );
}

export default function LabBenchmarkPage() {
  const { id } = useParams<{ id: string }>();
  const { p, can } = useSession();
  const toast = useToast();
  const [f, set] = useQueryState({ tab: "record" });
  const [editing, setEditing] = useState(false);
  const catalogue = useApi<LabCatalogue>(p("/lab/benchmarks"));
  const preview = useApi<Preview[]>(f.tab === "preview" ? p(`/lab/benchmarks/${id}/preview`) : null);
  const b = catalogue.data?.items.find((x) => x.dataset_id === id);
  const saved = () => { setEditing(false); void catalogue.reload(); };
  return (
    <>
      <PageHeader back={{ href: "/lab/benchmarks", label: "Benchmark registry" }} title={b?.name ?? "Benchmark"} subtitle={b?.governance.objective} actions={b && <><ButtonLink variant="ghost" href={`/datasets/${id}`}>Cases</ButtonLink>{can(...BUILD) && <><Button icon={Pencil} onClick={() => setEditing(true)}>Edit record</Button><ButtonLink variant="primary" icon={FlaskConical} href={`/lab/evaluations/new?dataset=${id}`}>Evaluate</ButtonLink></>}</>} />
      <Async resource={catalogue}>
        {(d) => !b ? <div className="panel"><Empty title="This benchmark is not in the project" /></div> : (
          <div className="space-y-4">
            <Tabs label="Benchmark sections" value={f.tab} onChange={(tab) => set({ tab })} items={[{ id: "record", label: "Record" }, { id: "preview", label: "What the model sees" }, { id: "acceptance", label: "Acceptance" }, { id: "integrity", label: "Integrity" }]} />
            {f.tab === "record" && <>
              <Panel><dl className="grid gap-5 text-sm sm:grid-cols-2 lg:grid-cols-4"><Fact label="Capability">{b.governance.capability ? d.capabilities[b.governance.capability]?.name : "Not set"}</Fact><Fact label="Cases">{integer(b.cases)}, version {b.version}</Fact><Fact label="Split">{title(b.governance.split ?? "test")}</Fact><Fact label="Licence">{b.governance.license || <Badge tone="gold">Not stated</Badge>}</Fact><Fact label="Source">{b.governance.source || "Not stated"}{b.governance.source_url && <a className="block break-all text-gold-hi underline underline-offset-4" href={b.governance.source_url} target="_blank" rel="noreferrer">{b.governance.source_url}</a>}</Fact><Fact label="Paper">{b.governance.paper || "None"}</Fact><Fact label="Protocol">{b.governance.protocol || "Not stated"}</Fact><Fact label="Possible exposure">{b.governance.contamination || "Unknown"}</Fact></dl></Panel>
              <div className="grid gap-4 xl:grid-cols-2"><Panel title="Scoring"><p className="text-sm text-soft">{b.governance.scoring}</p></Panel><Panel title="Limitations">{b.governance.limitations?.length ? <ul className="list-disc space-y-1.5 pl-5 text-sm text-soft">{b.governance.limitations.map((l) => <li key={l}>{l}</li>)}</ul> : <p className="text-sm text-soft">None written down.</p>}</Panel></div>
              {!!b.governance.references?.length && <Panel flush title="Published figures" note="For context only. They were produced under other settings."><Table caption="Published figures" rows={b.governance.references} rowKey={(r) => r.model + r.value} columns={[{ key: "m", header: "Model", cell: (r) => r.model }, { key: "v", header: "Value", cell: (r) => r.value }, { key: "c", header: "Settings", cell: (r) => r.conditions }, { key: "s", header: "Source", cell: (r) => <a href={r.source_url} target="_blank" rel="noreferrer" className="break-all text-gold-hi underline">{r.source_url}</a> }]} /></Panel>}
            </>}
            {f.tab === "preview" && <Async resource={preview}>{(cases) => <div className="grid gap-4 xl:grid-cols-2">{cases.map((c) => <Panel key={c.key} title={title(c.category)} note={`${c.key}${c.turns > 1 ? `, ${c.turns} turns` : ""}`}><div className="space-y-3">{c.system && <Code title="System" text={c.system} max="8rem" />}<Code title="Message" text={c.text} max="14rem" />{/* eslint-disable-next-line @next/next/no-img-element -- a data URL has nothing to optimise */}
              {c.images.map((src, i) => <img key={i} src={src} alt={`Picture sent with case ${c.key}`} className="max-h-52 rounded-md border border-line" />)}<p className="text-[13px] text-soft">Reference: <code className="text-mint">{pretty(c.expected) || "none"}</code>, scored by {title(c.scoring).toLowerCase()}: {d.scorers[c.scoring]}</p></div></Panel>)}</div>}</Async>}
            {f.tab === "acceptance" && <><AcceptanceForm key={b.governance.acceptance?.version} b={b} metrics={d.acceptance_metrics} onSaved={saved} /><p className="px-1 text-[13px] text-mute">Example: {percent(0.9, 0)} success, or a P95 of {duration(5000)}.</p></>}
            {f.tab === "integrity" && <IntegrityPanel datasetId={id} />}
            {editing && <GovernanceDialog b={b} capabilities={d.capabilities} onClose={() => setEditing(false)} onSaved={() => { toast("Saved"); saved(); }} />}
          </div>
        )}
      </Async>
    </>
  );
}
