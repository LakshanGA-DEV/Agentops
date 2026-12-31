"use client";

import { Download, Play, RotateCw, Square, Trash2 } from "lucide-react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useState } from "react";
import { GatePanel } from "@/components/gate";
import { ProvenancePanel } from "@/components/provenance";
import { BenchmarkView } from "@/components/results";
import { PageHeader } from "@/components/shell";
import { Async, Button, ButtonLink, Code, Confirm, Fact, Meter, Notice, Panel, Status, Table, Tabs, useToast } from "@/components/ui";
import { api, download } from "@/lib/api";
import { dateTime, percent } from "@/lib/format";
import { useAction, useApi, useQueryState } from "@/lib/hooks";
import { BUILD, LEAD, useSession } from "@/lib/session";
import type { BenchmarkDetail } from "@/lib/types";

export default function BenchmarkPage() {
  const { id } = useParams<{ id: string }>();
  const { p, can, role } = useSession();
  const router = useRouter();
  const toast = useToast();
  const { busy, run } = useAction();
  const [f, set] = useQueryState({ tab: "results" });
  const [removing, setRemoving] = useState(false);
  const benchmark = useApi<BenchmarkDetail>(p(`/benchmarks/${id}`), (b) => (["queued", "running"].includes(b.status) ? 2000 : false));
  const b = benchmark.data;
  const live = b && ["queued", "running"].includes(b.status);
  const act = (path: string, text: string) => run(async () => { const r = await api.post<{ id: string }>(p(`/benchmarks/${id}${path}`)); toast(text); if (r.id !== id) router.push(`/benchmarks/${r.id}`); else await benchmark.reload(); }, (e) => toast(e, "crimson"));
  return (
    <>
      <PageHeader back={{ href: "/benchmarks", label: "Benchmarks" }} title={<>{b?.name ?? "Benchmark"}{b && <Status value={b.status} />}</>} subtitle={b && `${b.snapshot.dataset?.name} version ${b.snapshot.dataset?.version}, ${b.trials} ${b.trials === 1 ? "trial" : "trials"}, seed ${b.seed}`}
        actions={b && <>
          {live && can(...BUILD) && <Button icon={Square} busy={busy} onClick={() => act("/cancel", "Cancelled")}>Cancel</Button>}
          {b.status === "interrupted" && can(...BUILD) && <Button variant="primary" icon={Play} busy={busy} onClick={() => act("/resume", "Resumed")}>Resume</Button>}
          {!live && can(...BUILD) && <Button icon={RotateCw} busy={busy} onClick={() => act("/rerun", "Started again with the same setup")}>Run again</Button>}
          {role !== "viewer" && <><Button variant="ghost" icon={Download} onClick={() => void download(p(`/benchmarks/${id}/export?format=csv`), `${b.name}.csv`).catch((e: Error) => toast(e.message, "crimson"))}>CSV</Button><Button variant="ghost" icon={Download} onClick={() => void download(p(`/benchmarks/${id}/export?format=json`), `${b.name}.json`).catch((e: Error) => toast(e.message, "crimson"))}>JSON</Button></>}
          {!live && can(...LEAD) && <Button variant="ghost" icon={Trash2} onClick={() => setRemoving(true)}>Delete</Button>}
        </>} />
      <Async resource={benchmark}>
        {(d) => (
          <div className="space-y-4">
            {live && <Panel><p className="num mb-2 flex justify-between text-sm"><span>{d.done} of {d.total} runs</span><span>{percent(d.total ? d.done / d.total : 0, 0)}</span></p><Meter value={d.total ? d.done / d.total : 0} label="Benchmark progress" /><p className="mt-2 text-[13px] text-mute">Figures below are partial until it ends. You can leave this page.</p></Panel>}
            {d.status === "interrupted" && <Notice tone="gold" title="The server restarted">Finished runs are kept. Resume to run the rest.</Notice>}
            {d.error && <Notice tone="crimson">{d.error}</Notice>}
            {d.results.configurations.some((c) => c.metrics.synthetic) && <Notice tone="violet" title="Synthetic runs">The simulator produced these. They show that the method works and say nothing about real models.</Notice>}
            <Tabs label="Benchmark sections" value={f.tab} onChange={(tab) => set({ tab })} items={[{ id: "results", label: "Results" }, { id: "tasks", label: "Tasks", count: d.results.cases.length }, { id: "gate", label: "Quality gate" }, { id: "repro", label: "Reproducibility" }]} />
            {f.tab === "results" && <BenchmarkView results={d.results} />}
            {f.tab === "results" && d.snapshot.dataset?.provenance && <ProvenancePanel value={d.snapshot.dataset.provenance} />}
            {f.tab === "tasks" && <Panel flush title="Success on each task" note="Sorted with the hardest first" actions={<ButtonLink small variant="ghost" href={`/traces?benchmark_id=${id}`}>All runs</ButtonLink>}>
              <Table caption="Success by task" rows={[...d.results.cases].sort((x, y) => Math.min(...Object.values(x.rates).map((v) => v ?? 1)) - Math.min(...Object.values(y.rates).map((v) => v ?? 1)))} rowKey={(x) => x.case} href={(x) => `/traces?q=${encodeURIComponent(x.case)}`} columns={[{ key: "c", header: "Task", cell: (x) => <code className="text-[13px]">{x.case}</code> }, ...d.results.configurations.map((c) => ({ key: c.id, header: c.label, align: "right" as const, cell: (x: (typeof d.results.cases)[number]) => { const v = x.rates[c.label]; return <span className={v === null || v === undefined ? "text-mute" : v === 1 ? "text-mint" : v === 0 ? "text-[#ff7484]" : "text-gold-hi"}>{percent(v, 0)}</span>; } }))]} />
            </Panel>}
            {f.tab === "gate" && <GatePanel key={d.id} benchmark={d} />}
            {f.tab === "repro" && <div className="grid items-start gap-4 xl:grid-cols-2">
              <Panel title="Setup"><dl className="grid grid-cols-2 gap-4 text-sm"><Fact label="Dataset">{d.snapshot.dataset?.name}, version {d.snapshot.dataset?.version}</Fact><Fact label="Dataset hash"><code className="text-xs">{d.snapshot.dataset?.content_hash.slice(0, 16)}</code></Fact><Fact label="Trials and seed">{d.trials} {d.trials === 1 ? "trial" : "trials"}, seed {d.seed}</Fact><Fact label="Price table">{d.snapshot.price_version ? `Version ${d.snapshot.price_version}` : "None"}</Fact><Fact label="Started">{dateTime(d.created_at)}</Fact><Fact label="Finished">{dateTime(d.finished_at)}</Fact>{d.experiment_id && <Fact label="Experiment"><Link className="text-gold-hi underline underline-offset-4" href={`/experiments/${d.experiment_id}`}>Open</Link></Fact>}</dl></Panel>
              <Code title="Stored snapshot" text={JSON.stringify(d.snapshot, null, 2)} max="36rem" />
            </div>}
          </div>
        )}
      </Async>
      <Confirm open={removing} onClose={() => setRemoving(false)} title="Delete this benchmark?" action="Delete benchmark" phrase={b?.name} onConfirm={async () => { await api.delete(p(`/benchmarks/${id}`)); toast("Benchmark deleted"); router.push("/benchmarks"); }}><p>All {b?.total} of its runs are deleted too. This cannot be undone.</p></Confirm>
    </>
  );
}
