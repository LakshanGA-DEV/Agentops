"use client";

import { FlaskConical, Pencil, PlugZap, Trash2 } from "lucide-react";
import { useParams, useRouter } from "next/navigation";
import { useState } from "react";
import { IntervalPlot } from "@/components/charts";
import { EvaluationTable, pair, span } from "@/components/lab-parts";
import { PageHeader } from "@/components/shell";
import { Async, Badge, Button, ButtonLink, Code, Confirm, Fact, Notice, Panel, Status, SyntheticBadge, Table, Tabs, useToast } from "@/components/ui";
import { api } from "@/lib/api";
import { ago, dateTime, integer, percent, points, title } from "@/lib/format";
import { useAction, useApi, useQueryState } from "@/lib/hooks";
import { BUILD, LEAD, useSession } from "@/lib/session";
import type { LabCoverage, LabDrift, LabEvaluationRow, LabModel } from "@/lib/types";

type Detail = LabModel & { history: LabEvaluationRow[]; coverage: LabCoverage["models"][number]; drift: LabDrift[] };

function Drift({ rows }: { rows: LabDrift[] }) {
  const repeated = rows.filter((d) => d.points.length > 1);
  if (!repeated.length) return <div className="panel p-6 text-sm text-soft">Nothing to compare yet. Run the same benchmark with the same settings again, and the difference appears here.</div>;
  return (
    <div className="space-y-4">
      {repeated.map((d) => (
        <Panel key={d.protocol_hash} title={`${d.dataset} v${d.dataset_version}`} note="The same questions and settings at different times">
          <IntervalPlot rows={d.points.map((x) => ({ label: `${dateTime(x.at)}${x.identity.label && new Set(d.points.map((o) => o.identity.label)).size > 1 ? `, ${x.identity.label}` : ""}`, value: x.rate, interval: pair(x.interval) }))} />
          <ul className="mt-5 space-y-3">{d.changes.map((c, i) => <li key={i} className="rounded-md border border-line p-3 text-sm"><span className="flex flex-wrap items-center gap-2"><Badge tone={c.distinguishable ? "ember" : "slate"}>{title(c.kind)}</Badge><span className="num font-medium">{points(c.difference)}</span><span className="text-[13px] text-mute">95% interval {points(c.low)} to {points(c.high)}, adjusted p {c.p_adjusted.toFixed(3)}</span></span><p className="mt-1.5 text-[13px] text-soft">{c.explanation}</p></li>)}</ul>
        </Panel>
      ))}
      <Notice>A difference between two dates has three possible causes: the model changed, the serving settings changed, or it is ordinary variation. The model ID that the provider reports with each answer is stored, and an unexplained shift is described as exactly that.</Notice>
    </div>
  );
}

export default function ModelPage() {
  const { id } = useParams<{ id: string }>();
  const { p, project, can } = useSession();
  const router = useRouter();
  const toast = useToast();
  const { busy, run } = useAction();
  const [f, set] = useQueryState({ tab: "coverage" });
  const [removing, setRemoving] = useState(false);
  const model = useApi<Detail>(p(`/lab/models/${id}`));
  const m = model.data;
  const test = () => run(async () => { const r = await api.post<LabModel>(p(`/lab/models/${id}/test`)); toast(r.status_detail || "Tested", r.status === "connected" ? "mint" : "crimson"); await model.reload(); }, (e) => toast(e, "crimson"));
  return (
    <>
      <PageHeader back={{ href: "/lab/models", label: "Model registry" }} title={<>{m?.name ?? "Model"}{!project.is_demo && m?.adapter.synthetic && <SyntheticBadge />}</>} subtitle={m && <code>{m.provider} / {m.model}</code>} actions={m && can(...BUILD) && <><Button icon={PlugZap} busy={busy} onClick={test}>Test connection</Button><ButtonLink icon={Pencil} href={`/lab/models/${id}/edit`}>Edit</ButtonLink><ButtonLink variant="primary" icon={FlaskConical} href={`/lab/evaluations/new?model=${id}`}>Evaluate</ButtonLink></>} />
      <Async resource={model}>
        {(d) => (
          <div className="space-y-4">
            <Panel><dl className="grid grid-cols-2 gap-5 text-sm md:grid-cols-4">
              <Fact label="Connection"><Status value={d.adapter.synthetic ? "connected" : d.status} /><span className="mt-1 block text-[13px] text-mute">{d.status_detail}{d.last_verified_at && `, ${ago(d.last_verified_at)}`}</span></Fact><Fact label="Version">{d.version_label || "Not given"}</Fact><Fact label="Reported by the provider">{d.observed_model || "Not seen yet"}</Fact><Fact label="Input">{d.modalities.map(title).join(", ")}</Fact>
              <Fact label="Context window">{d.context_window ? `${integer(d.context_window)} tokens` : "Not given"}{d.context_source && <span className="block text-[13px] break-all text-mute">{d.context_source}</span>}</Fact><Fact label="Runs on">{({ api: "Provider's API", local: "Own hardware", synthetic: "Simulator" })[d.deployment]}</Fact><Fact label="Evaluations">{d.evaluations}</Fact><Fact label="Registered">{dateTime(d.created_at)}</Fact>
              {Object.entries(d.runtime).filter(([, v]) => v).map(([k, v]) => <Fact key={k} label={title(k)}>{String(v)}</Fact>)}
            </dl>{d.notes && <p className="mt-4 border-t border-line pt-4 text-sm text-soft">{d.notes}</p>}{Object.keys(d.parameters).length > 0 && <div className="mt-4"><Code title="Extra request settings" text={JSON.stringify(d.parameters, null, 2)} /></div>}</Panel>
            <Tabs label="Model sections" value={f.tab} onChange={(tab) => set({ tab })} items={[{ id: "coverage", label: "Coverage" }, { id: "drift", label: "Changes over time" }, { id: "history", label: "Evaluations", count: d.history.length }, ...(can(...LEAD) ? [{ id: "manage", label: "Manage" }] : [])]} />
            {f.tab === "coverage" && <>
              <Notice title="Scope of what is known">{d.coverage.scope}</Notice>
              <Panel flush><Table caption="Capability coverage" rows={Object.entries(d.coverage.cells)} rowKey={([k]) => k} columns={[{ key: "c", header: "Capability", cell: ([k]) => <span className="font-medium">{title(k)}</span> }, { key: "s", header: "State", cell: ([, v]) => <span><Status value={v.status} />{v.reason && <span className="mt-1 block text-[13px] text-mute">{v.reason}</span>}</span> }, { key: "r", header: "Results", cell: ([, v]) => <ul className="text-[13px] leading-6">{v.results.map((r) => <li key={r.evaluation_id}><a className="hover:text-gold-hi" href={`/lab/evaluations/${r.evaluation_id}`}>{r.dataset}: <span className="num font-medium">{percent(r.rate)}</span> <span className="text-mute">({span(r.interval)}, {r.tasks} tasks)</span></a></li>)}</ul> }, { key: "n", header: "Not measured", hide: "md", cell: ([, v]) => <span className="block max-w-xs text-[13px] text-mute">{v.not_measured}</span> }]} /></Panel>
              {(d.coverage.unavailable_metrics.length > 0 || d.coverage.unsupported_modalities.length > 0) && <Panel title="Cannot be measured for this model"><ul className="list-disc space-y-1 pl-5 text-sm text-soft">{d.coverage.unavailable_metrics.map((x) => <li key={x}>{x}</li>)}{d.coverage.unsupported_modalities.length > 0 && <li>No input of this kind: {d.coverage.unsupported_modalities.join(", ")}</li>}</ul></Panel>}
            </>}
            {f.tab === "drift" && <Drift rows={d.drift} />}
            {f.tab === "history" && <Panel flush><EvaluationTable rows={d.history} showModel={false} /></Panel>}
            {f.tab === "manage" && <Panel title="Delete"><div className="flex flex-wrap items-center justify-between gap-4"><p className="max-w-lg text-sm text-soft">A model with evaluations cannot be deleted, because its results would lose their source. Set it inactive in Edit instead.</p><Button variant="danger" icon={Trash2} onClick={() => setRemoving(true)}>Delete model</Button></div></Panel>}
          </div>
        )}
      </Async>
      <Confirm open={removing} onClose={() => setRemoving(false)} title="Delete this model?" action="Delete model" onConfirm={async () => { await api.delete(p(`/lab/models/${id}`)); toast("Deleted"); router.push("/lab/models"); }}><p>It is removed from the registry.</p></Confirm>
    </>
  );
}
