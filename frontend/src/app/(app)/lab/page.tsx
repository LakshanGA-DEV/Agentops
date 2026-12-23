"use client";

import { BrainCircuit, FlaskConical, Plus } from "lucide-react";
import Link from "next/link";
import { EvaluationTable, span } from "@/components/lab-parts";
import { PageHeader } from "@/components/shell";
import { Async, ButtonLink, cx, Empty, Meter, Notice, Panel, Status } from "@/components/ui";
import { compact, duration, integer, money, percent, title } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import { BUILD, useSession } from "@/lib/session";
import type { LabCoverage, LabEvaluationRow } from "@/lib/types";

interface LabOverview {
  models: number; statuses: Record<string, number>; answers: number; cost_usd: number | null; without_cost: number; synthetic_only: boolean; coverage: LabCoverage; recent: LabEvaluationRow[];
  problems: { case_key: string; verdict: string; evaluation_id: string; name: string }[]; trend: { id: string; model: string; capability: string; latency_median_ms: number | null }[];
}

export default function LabOverviewPage() {
  const { p, can } = useSession();
  const overview = useApi<LabOverview>(p("/lab/overview"), (d) => ((d.statuses.running ?? 0) + (d.statuses.queued ?? 0) ? 3000 : false));
  const build = can(...BUILD);
  return (
    <>
      <PageHeader title="Model Intelligence Lab" subtitle="What each model can do on its own, before any agent is built around it" actions={build && <><ButtonLink icon={Plus} href="/lab/models/new">Register a model</ButtonLink><ButtonLink variant="primary" icon={FlaskConical} href="/lab/evaluations/new">New evaluation</ButtonLink></>} />
      <Async resource={overview}>
        {(d) => !d.models ? <div className="panel"><Empty icon={BrainCircuit} title="No models registered yet" action={build && <ButtonLink variant="primary" href="/lab/models/new">Register a model</ButtonLink>}>Register a model, choose a benchmark, look at the estimate, and start it yourself. Nothing runs on its own.</Empty></div> : (
          <div className="space-y-4">
            {d.synthetic_only && <Notice tone="violet" title="Synthetic results only">These come from the built-in simulator. They show how the lab works and say nothing about any real model.</Notice>}
            <dl className="panel grid grid-cols-2 divide-line md:grid-cols-4 md:divide-x">{([["Models", integer(d.models)], ["Finished evaluations", integer(d.statuses.completed ?? 0)], ["Answers scored", compact(d.answers)], ["Est. cost", money(d.cost_usd)]] as const).map(([k, v]) => <div key={k} className="px-5 py-4"><dt className="text-[13px] text-soft">{k}</dt><dd className="num mt-1 text-2xl font-semibold">{v}</dd></div>)}</dl>
            <Panel title="Coverage" note="Success on each capability's own tasks. Figures in different columns measure different things, so no total is shown.">
              <div className="relative overflow-x-auto"><table className="w-full min-w-[820px] text-sm"><caption className="sr-only">Success by model and capability</caption>
                <thead><tr><th scope="col" className="p-2 text-left text-[13px] font-medium text-mute">Model</th>{d.coverage.capabilities.map((c) => <th key={c.key} scope="col" className="p-2 text-left text-[13px] font-medium text-mute">{title(c.key)}</th>)}</tr></thead>
                <tbody>{d.coverage.models.map((m) => <tr key={m.id} className="border-t border-line"><th scope="row" className="p-2 text-left font-medium whitespace-nowrap"><Link className="hover:text-gold-hi" href={`/lab/models/${m.id}`}>{m.name}</Link></th>{d.coverage.capabilities.map((c) => { const cell = m.cells[c.key]!; const r = cell.results[0]; return <td key={c.key} className="p-2">{r ? <Link href={`/lab/evaluations/${r.evaluation_id}`} title={`${r.dataset}: ${span(r.interval)}`} className="block rounded-sm hover:text-gold-hi"><span className="num font-medium">{percent(r.rate, 0)}</span><Meter value={r.rate} label={`${m.name}, ${title(c.key)}`} /></Link> : <span className={cx("text-xs", cell.status === "not_supported" ? "text-mute" : "text-soft")} title={cell.reason}>{cell.status === "not_supported" ? "Not supported" : "Not evaluated"}</span>}</td>; })}</tr>)}</tbody></table></div>
            </Panel>
            <div className="grid items-start gap-4 xl:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]">
              <Panel flush title="Recent evaluations" actions={<Link href="/lab/history" className="text-[13px] text-gold-hi hover:underline">All</Link>}><EvaluationTable brief rows={d.recent} /></Panel>
              <div className="min-w-0 space-y-4">
                <Panel title="Answers to look at">{d.problems.length ? <ul className="space-y-3 text-[13px]">{d.problems.map((x, i) => <li key={i} className="flex items-start justify-between gap-3"><Link href={`/lab/evaluations/${x.evaluation_id}?tab=answers&verdict=${x.verdict}`} className="min-w-0 hover:text-gold-hi"><code>{x.case_key}</code><span className="block truncate text-mute">{x.name}</span></Link><Status value={x.verdict} /></li>)}</ul> : <p className="text-sm text-soft">No unreadable, missing or unsupported answers.</p>}</Panel>
                <Panel title="Median time by evaluation" note="The last ones, newest first"><ul className="space-y-2 text-[13px]">{[...d.trend].reverse().slice(0, 6).map((t) => <li key={t.id} className="flex justify-between gap-3"><span className="truncate text-soft">{t.model}, {title(t.capability)}</span><span className="num">{duration(t.latency_median_ms)}</span></li>)}</ul></Panel>
              </div>
            </div>
          </div>
        )}
      </Async>
    </>
  );
}
