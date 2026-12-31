"use client";

import { Download, FlaskConical, Pencil, Plus, Trash2 } from "lucide-react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useState } from "react";
import { fromPairs, PairsEditor, toPairs, type Pair } from "@/components/inputs";
import { BenchmarkView } from "@/components/results";
import { PageHeader } from "@/components/shell";
import { Async, Button, ButtonLink, Checkbox, Confirm, Dialog, Empty, Fact, Field, Input, Notice, Panel, Select, Status, Table, Textarea, useToast } from "@/components/ui";
import { api, download } from "@/lib/api";
import { percent } from "@/lib/format";
import { useAction, useApi } from "@/lib/hooks";
import { BUILD, LEAD, useSession } from "@/lib/session";
import type { BenchmarkRow, ExperimentDetail } from "@/lib/types";

const TEXTS = [["research_question", "Question"], ["hypothesis", "What was expected"], ["design", "Design"], ["limitations", "Limitations"], ["interpretation", "Interpretation"]] as const;

function Editor({ experiment: e, onClose, onSaved }: { experiment: ExperimentDetail; onClose: () => void; onSaved: () => void }) {
  const { p } = useSession();
  const { busy, run } = useAction();
  const [form, setForm] = useState({ title: e.title, status: e.status, research_question: e.research_question, hypothesis: e.hypothesis, design: e.design, limitations: e.limitations, interpretation: e.interpretation });
  const [variables, setVariables] = useState<Pair[]>(toPairs(e.variables));
  const [error, setError] = useState<string | null>(null);
  const ran = e.benchmarks.length + e.model_evaluations.length > 0;
  const save = () => run(async () => { await api.patch(p(`/experiments/${e.id}`), { ...form, variables: fromPairs(variables) }); onSaved(); }, setError);
  return (
    <Dialog open wide onClose={onClose} title={`Edit ${e.code}`} footer={<><Button onClick={onClose}>Cancel</Button><Button variant="primary" busy={busy} disabled={!form.title.trim()} onClick={save}>Save</Button></>}>
      <div className="space-y-4">
        <div className="grid gap-4 sm:grid-cols-[1fr_160px]"><Field label="Title" required>{(f) => <Input {...f} value={form.title} onChange={(x) => setForm({ ...form, title: x.target.value })} />}</Field><Field label="State">{(f) => <Select {...f} value={form.status} onChange={(x) => setForm({ ...form, status: x.target.value as typeof form.status })}><option value="draft">Draft</option><option value="active">Active</option><option value="completed">Completed</option></Select>}</Field></div>
        {ran && form.hypothesis !== e.hypothesis && <Notice tone="gold">Results already exist. Changing the expectation now would make it look like a prediction. The audit log records the edit.</Notice>}
        {TEXTS.map(([key, label]) => <Field key={key} label={label}>{(f) => <Textarea {...f} rows={key === "design" || key === "interpretation" ? 4 : 2} value={form[key]} onChange={(x) => setForm({ ...form, [key]: x.target.value })} />}</Field>)}
        <PairsEditor label="Variables" keyLabel="Role, such as Independent" valueLabel="What it is" pairs={variables} onChange={setVariables} />
        {error && <Notice tone="crimson">{error}</Notice>}
      </div>
    </Dialog>
  );
}

function LinkBenchmarks({ experiment: e, onClose, onSaved }: { experiment: ExperimentDetail; onClose: () => void; onSaved: () => void }) {
  const { p } = useSession();
  const toast = useToast();
  const { busy, run } = useAction();
  const all = useApi<BenchmarkRow[]>(p("/benchmarks"));
  const [ids, setIds] = useState(e.benchmarks.map((b) => b.id));
  const save = () => run(async () => { await api.patch(p(`/experiments/${e.id}`), { benchmark_ids: ids }); onSaved(); }, (x) => toast(x, "crimson"));
  return (
    <Dialog open onClose={onClose} title="Link benchmarks" footer={<><Button onClick={onClose}>Cancel</Button><Button variant="primary" busy={busy} onClick={save}>Save</Button></>}>
      <Async resource={all}>{(rows) => rows.length ? <div className="space-y-3">{rows.map((b) => <Checkbox key={b.id} checked={ids.includes(b.id)} onChange={(v) => setIds(v ? [...ids, b.id] : ids.filter((x) => x !== b.id))}>{b.name}<span className="block text-[13px] text-mute">{b.total} runs{b.experiment_id && b.experiment_id !== e.id && ". Now linked to another experiment; it will move here."}</span></Checkbox>)}</div> : <p className="text-sm text-soft">There are no benchmarks yet.</p>}</Async>
    </Dialog>
  );
}

export default function ExperimentPage() {
  const { id } = useParams<{ id: string }>();
  const { p, can, role } = useSession();
  const router = useRouter();
  const toast = useToast();
  const [dialog, setDialog] = useState<"edit" | "link" | "delete" | null>(null);
  const experiment = useApi<ExperimentDetail>(p(`/experiments/${id}`), (x) => (x.benchmarks.some((b) => ["queued", "running"].includes(b.status)) ? 3000 : false));
  const e = experiment.data;
  const write = can(...LEAD, "researcher");
  const get = (format: string, end: string) => void download(p(`/experiments/${id}/report?format=${format}`), `${e?.code}.${end}`).catch((x: Error) => toast(x.message, "crimson"));
  const saved = () => { setDialog(null); toast("Saved"); void experiment.reload(); };
  return (
    <>
      <PageHeader back={{ href: "/experiments", label: "Experiments" }} title={<>{e ? `${e.code}: ${e.title}` : "Experiment"}{e && <Status value={e.status} />}</>}
        actions={e && <>{role !== "viewer" && <><Button variant="ghost" icon={Download} onClick={() => get("markdown", "md")}>Report</Button><Button variant="ghost" icon={Download} onClick={() => get("json", "json")}>JSON</Button><Button variant="ghost" icon={Download} onClick={() => get("csv", "csv")}>CSV</Button></>}{write && <Button icon={Pencil} onClick={() => setDialog("edit")}>Edit</Button>}</>} />
      <Async resource={experiment}>
        {(d) => (
          <div className="space-y-4">
            <Panel title="Plan"><dl className="grid gap-x-8 gap-y-5 text-sm lg:grid-cols-2">{TEXTS.slice(0, 4).map(([k, l]) => <Fact key={k} label={l}><span className="whitespace-pre-wrap">{d[k] || <span className="text-mute">Not written yet</span>}</span></Fact>)}{Object.entries(d.variables).map(([k, v]) => <Fact key={k} label={`${k} variable`}>{v}</Fact>)}</dl></Panel>
            {d.interpretation && <Panel title="Interpretation" note="Written by a person, not computed"><p className="text-sm whitespace-pre-wrap">{d.interpretation}</p></Panel>}
            {!d.benchmarks.length && !d.model_evaluations.length && <div className="panel"><Empty icon={FlaskConical} title="No results yet" action={write && <><ButtonLink variant="primary" icon={Plus} href={`/benchmarks/new?experiment=${id}`}>Run a benchmark</ButtonLink><ButtonLink href={`/lab/evaluations/new?experiment=${id}`}>Evaluate models</ButtonLink><Button onClick={() => setDialog("link")}>Link an existing one</Button></>} /></div>}
            {d.benchmarks.map((b) => <section key={b.id} aria-label={b.name} className="space-y-4"><h2 className="flex flex-wrap items-center gap-3 pt-3 text-lg font-semibold"><Link href={`/benchmarks/${b.id}`} className="hover:text-gold-hi">{b.name}</Link><Status value={b.status} /><span className="text-sm font-normal text-mute">{b.runs} agent runs, {b.trials} {b.trials === 1 ? "trial" : "trials"}, seed {b.seed}</span></h2><BenchmarkView results={b.results} /></section>)}
            {d.model_evaluations.length > 0 && <Panel flush title="Model evaluations" note="These measure models alone, so they are not compared with the agent results above."><Table caption="Model evaluations" rows={d.model_evaluations} rowKey={(m) => m.id} href={(m) => `/lab/evaluations/${m.id}`} columns={[{ key: "n", header: "Model", cell: (m) => <span className="font-medium">{m.model_name}</span> }, { key: "d", header: "Dataset", cell: (m) => `${m.protocol.dataset} v${m.protocol.dataset_version}` }, { key: "r", header: "Success", align: "right", cell: (m) => percent(m.summary.success?.rate) }, { key: "t", header: "Trials", align: "right", cell: (m) => m.trials }, { key: "s", header: "Status", cell: (m) => <Status value={m.status} /> }]} /></Panel>}
            {(d.benchmarks.length > 0 || d.model_evaluations.length > 0) && can(...BUILD) && <div className="flex flex-wrap gap-2"><ButtonLink icon={Plus} href={`/benchmarks/new?experiment=${id}`}>Add a benchmark</ButtonLink><ButtonLink icon={Plus} href={`/lab/evaluations/new?experiment=${id}`}>Add model evaluations</ButtonLink>{write && <Button onClick={() => setDialog("link")}>Change linked benchmarks</Button>}</div>}
            {can(...LEAD) && <div className="flex justify-end"><Button variant="ghost" icon={Trash2} onClick={() => setDialog("delete")}>Delete experiment</Button></div>}
            {dialog === "edit" && <Editor experiment={d} onClose={() => setDialog(null)} onSaved={saved} />}
            {dialog === "link" && <LinkBenchmarks experiment={d} onClose={() => setDialog(null)} onSaved={saved} />}
          </div>
        )}
      </Async>
      <Confirm open={dialog === "delete"} onClose={() => setDialog(null)} title="Delete this experiment?" action="Delete experiment" onConfirm={async () => { await api.delete(p(`/experiments/${id}`)); toast("Deleted. Its benchmarks were kept."); router.push("/experiments"); }}><p>The plan and interpretation are removed. Benchmarks and evaluations are kept.</p></Confirm>
    </>
  );
}
