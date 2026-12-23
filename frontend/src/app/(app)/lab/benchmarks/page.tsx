"use client";

import { Download, FlaskConical, ShieldCheck } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { NumberField } from "@/components/inputs";
import { PageHeader } from "@/components/shell";
import { Async, Badge, Button, ButtonLink, Dialog, Empty, Field, Notice, Panel, Select, SyntheticBadge, Table, Tabs, useToast } from "@/components/ui";
import { api } from "@/lib/api";
import { integer, title } from "@/lib/format";
import { useAction, useApi, useQueryState } from "@/lib/hooks";
import { BUILD, useSession } from "@/lib/session";
import type { LabCatalogue } from "@/lib/types";

type External = LabCatalogue["external"][number];

function AddExternal({ spec, onClose }: { spec: External; onClose: () => void }) {
  const { p } = useSession();
  const router = useRouter();
  const { busy, run } = useAction();
  const [config, setConfig] = useState(spec.config);
  const [limit, setLimit] = useState<number | null>(200);
  const [seed, setSeed] = useState<number | null>(0);
  const [file, setFile] = useState<{ filename: string; content: string } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const add = () => run(async () => { setError(null); const d = await api.post<{ dataset_id: string }>(p(`/lab/external/${spec.key}`), { config, limit: limit ?? 200, seed: seed ?? 0, ...(file ?? {}) }); router.push(`/lab/benchmarks/${d.dataset_id}`); }, setError);
  return (
    <Dialog open wide onClose={onClose} title={`Add ${spec.name}`} footer={<><Button onClick={onClose}>Cancel</Button><Button variant="primary" busy={busy} onClick={add}>{file ? "Import the file" : "Fetch from Hugging Face"}</Button></>}>
      <div className="space-y-5">
        <dl className="grid grid-cols-[110px_1fr] gap-y-2 text-sm"><dt className="text-mute">Source</dt><dd><a href={spec.url} target="_blank" rel="noreferrer" className="text-gold-hi underline underline-offset-4">{spec.repo}</a></dd><dt className="text-mute">Licence</dt><dd>{spec.license}</dd><dt className="text-mute">Paper</dt><dd>{spec.paper}</dd><dt className="text-mute">Split</dt><dd>{spec.split}, {spec.size}</dd></dl>
        <Notice tone="gold" title="Public questions">{spec.contamination}</Notice>
        <div className="grid gap-4 sm:grid-cols-3">
          {spec.configs.length > 1 && <Field label="Part">{(f) => <Select {...f} value={config} onChange={(e) => setConfig(e.target.value)}>{spec.configs.map((c) => <option key={c}>{c}</option>)}</Select>}</Field>}
          <NumberField label="Questions" min={10} max={10000} value={limit} onChange={setLimit} hint="A random sample" /><NumberField label="Sample seed" min={0} value={seed} onChange={setSeed} />
        </div>
        <Field label="Or use a file you downloaded" required={false} hint="JSON Lines or CSV with the original column names. Leave empty to fetch the rows.">{(f) => <input {...f} type="file" accept=".jsonl,.csv,.json" className="field" onChange={async (e) => { const chosen = e.target.files?.[0]; setFile(chosen ? { filename: chosen.name, content: await chosen.text() } : null); }} />}</Field>
        {error && <Notice tone="crimson">{error}</Notice>}
      </div>
    </Dialog>
  );
}

export default function LabBenchmarksPage() {
  const { p, can } = useSession();
  const toast = useToast();
  const { busy, run } = useAction();
  const [f, set] = useQueryState({ tab: "project" });
  const [adding, setAdding] = useState<External | null>(null);
  const catalogue = useApi<LabCatalogue>(p("/lab/benchmarks"));
  const build = can(...BUILD);
  const install = (key: string) => run(async () => { await api.post(p(`/lab/suites/${key}`)); toast("Added"); await catalogue.reload(); }, (e) => toast(e, "crimson"));
  return (
    <>
      <PageHeader title="Benchmark registry" subtitle="Where every question comes from, how it is scored, and what it cannot show" />
      <Async resource={catalogue}>
        {(d) => {
          const items = d.items.filter((x) => x.governance.capability);
          return (
            <div className="space-y-4">
              <Tabs label="Benchmark kind" value={f.tab} onChange={(tab) => set({ tab })} items={[{ id: "project", label: "In this project", count: items.length }, { id: "suites", label: "Built in", count: d.suites.length }, { id: "public", label: "Public", count: d.external.length }]} />
              {f.tab === "project" && <Panel flush><Table caption="Benchmarks in this project" rows={items} rowKey={(b) => b.dataset_id} href={(b) => `/lab/benchmarks/${b.dataset_id}`} empty={<Empty icon={ShieldCheck} title="No model benchmarks yet" action={<Button onClick={() => set({ tab: "suites" })}>Show built-in ones</Button>} />} columns={[
                { key: "n", header: "Benchmark", cell: (b) => <span><span className="flex flex-wrap items-center gap-2 font-medium">{b.name}{b.governance.synthetic && !b.name.toLowerCase().includes("synthetic") && <SyntheticBadge />}</span><span className="block max-w-xl truncate text-[13px] text-mute">{b.governance.objective}</span></span> }, { key: "c", header: "Capability", cell: (b) => title(b.governance.capability ?? "") },
                { key: "s", header: "Cases", align: "right", cell: (b) => integer(b.cases) }, { key: "l", header: "Licence", hide: "md", cell: (b) => <span className="block whitespace-nowrap text-[13px]" title={b.governance.license}>{b.governance.license?.split(",")[0] || <span className="text-gold-hi">Not stated</span>}</span> }, { key: "p", header: "Split", hide: "sm", cell: (b) => title(b.governance.split ?? "test") }, { key: "a", header: "Threshold", hide: "lg", cell: (b) => (b.governance.acceptance?.criteria.length ? <Badge tone="gold">Version {b.governance.acceptance.version}</Badge> : <span className="text-mute">None</span>) }, { key: "e", header: "Used", align: "right", cell: (b) => b.evaluations },
              ]} /></Panel>}
              {f.tab === "suites" && <><Notice>Written for this project, with fixed answers. They are small, so use them to check a set-up and to spot large problems, not to rank models.</Notice><ul className="grid gap-4 md:grid-cols-2 2xl:grid-cols-3">{d.suites.map((s) => <li key={s.key} className="panel flex flex-col p-5"><div className="flex items-start justify-between gap-3"><h2 className="font-semibold">{s.name}</h2><Badge>{s.size} cases</Badge></div><p className="mt-1.5 text-sm text-soft">{s.objective}</p><p className="mt-2 text-[13px] text-mute">Scoring: {s.scoring}</p><details className="mt-2 flex-1 text-[13px]"><summary className="text-gold-hi">Limitations</summary><ul className="mt-1 list-disc space-y-1 pl-4 text-soft">{s.limitations.map((l) => <li key={l}>{l}</li>)}</ul></details><div className="mt-4">{s.installed ? <Badge tone="mint">In this project</Badge> : build && <Button small busy={busy} onClick={() => install(s.key)}>Add to project</Button>}</div></li>)}</ul></>}
              {f.tab === "public" && <><Notice tone="gold" title="Public questions may be in a model's training data">A high score can then show memory and not ability. The licence and source of each one were read on {d.external[0]?.checked}.</Notice><ul className="grid gap-4 md:grid-cols-2 2xl:grid-cols-3">{d.external.map((x) => <li key={x.key} className="panel flex flex-col p-5"><div className="flex items-start justify-between gap-3"><h2 className="font-semibold">{x.name}</h2><Badge>{x.license}</Badge></div><p className="mt-1.5 flex-1 text-sm text-soft">{x.objective}</p><p className="mt-2 text-[13px] text-mute">Scoring: {x.scoring} {x.paper}.</p>{build && <Button small className="mt-4 self-start" icon={Download} onClick={() => setAdding(x)}>Add to project</Button>}</li>)}</ul>
                <Panel title="Not included, and why"><ul className="space-y-2 text-sm">{d.not_included.map((n) => <li key={n.name}><a href={n.url} target="_blank" rel="noreferrer" className="font-medium text-gold-hi underline underline-offset-4">{n.name}</a><span className="text-soft">: {n.reason}</span></li>)}</ul></Panel></>}
              {build && f.tab === "project" && <div className="flex gap-2"><ButtonLink href="/datasets" >Use your own cases</ButtonLink><ButtonLink variant="primary" icon={FlaskConical} href="/lab/evaluations/new">New evaluation</ButtonLink></div>}
            </div>
          );
        }}
      </Async>
      {adding && <AddExternal spec={adding} onClose={() => setAdding(null)} />}
    </>
  );
}
