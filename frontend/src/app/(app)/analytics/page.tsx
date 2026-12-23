"use client";

import { Coins, Repeat2, Sigma, Target } from "lucide-react";
import { FailureDonut, LatencyLines, Legend, TokensAndCost } from "@/components/charts";
import { MetricCard } from "@/components/metric";
import { RangePicker, useRange } from "@/components/range";
import { PageHeader } from "@/components/shell";
import { Async, Badge, ButtonLink, Empty, Meter, Notice, Panel, Table, Tabs, type Column } from "@/components/ui";
import { query } from "@/lib/api";
import { change, compact, duration, integer, money, percent, title } from "@/lib/format";
import { useApi, useQueryState } from "@/lib/hooks";
import { useSession } from "@/lib/session";
import type { AgentTotals, CategoryTotals, Daily, FailureShare, ModelTotals, PriceVersion, Totals } from "@/lib/types";

interface Cost { totals: Totals; previous: Totals; daily: Daily[]; agents: AgentTotals[]; models: ModelTotals[]; retry_overhead: number | null; price_version: PriceVersion | null }
interface Reliability {
  totals: Totals; agents: AgentTotals[]; categories: CategoryTotals[]; failures: FailureShare[]; daily: Daily[];
  tools: { tool: string; calls: number; errors: number; error_rate: number; latency_mean_ms: number }[]; stages: { stage: string; spans: number; total_ms: number; mean_ms: number; share: number }[];
  versions: (Totals & { agent: string; version: number; note: string; version_id: string })[];
}
interface Taxon { key: string; name: string; stage: string; description: string; suggestion: string }

const costColumns = <T extends Totals>(first: Column<T>): Column<T>[] => [
  first, { key: "r", header: "Runs", align: "right", cell: (x) => compact(x.runs) }, { key: "t", header: "Tokens in", align: "right", hide: "sm", cell: (x) => compact(x.input_tokens) }, { key: "o", header: "Tokens out", align: "right", hide: "sm", cell: (x) => compact(x.output_tokens) },
  { key: "c", header: "Est. cost", align: "right", cell: (x) => money(x.cost_usd) }, { key: "s", header: "Per success", align: "right", cell: (x) => money(x.cost_per_success_usd) }, { key: "p", header: "Priced", align: "right", hide: "md", cell: (x) => percent(x.cost_coverage, 0) },
];

function CostView({ range }: { range: { start: string; end: string } }) {
  const { p } = useSession();
  const cost = useApi<Cost>(p("/analytics/cost" + query(range)));
  return (
    <Async resource={cost}>
      {(d) => {
        const t = d.totals;
        const delta = change(t.cost_usd, d.previous.cost_usd);
        if (!t.runs) return <div className="panel"><Empty icon={Coins} title="No runs in this period" /></div>;
        return (
          <div className="space-y-4">
            {(t.cost_coverage ?? 0) < 1 && <Notice tone="gold" title={`${percent(t.cost_coverage, 0)} of runs have a complete price`} action={<ButtonLink small href="/integrations?tab=prices">Set prices</ButtonLink>}>Runs without a price or without reported tokens are left out of the totals. They are not counted as free.</Notice>}
            <div className="grid grid-cols-2 gap-3 xl:grid-cols-4">
              <MetricCard label="Estimated cost" value={money(t.cost_usd)} tone="ember" icon={Coins} delta={delta === null ? null : `${delta > 0 ? "+" : ""}${(delta * 100).toFixed(1)}%`} good={delta === null ? null : delta < 0} note="No earlier period" />
              <MetricCard label="Per success" value={money(t.cost_per_success_usd)} tone="mint" icon={Target} note={`${compact(t.successful)} successes`} />
              <MetricCard label="Tokens" value={t.input_tokens === null ? "n/a" : compact(t.input_tokens + (t.output_tokens ?? 0))} tone="gold" icon={Sigma} note={`${percent(t.usage_coverage, 0)} of runs reported usage`} />
              <MetricCard label="Spent on retries" value={percent(d.retry_overhead)} tone="crimson" icon={Repeat2} note={`${integer(t.retries)} retries`} />
            </div>
            <Panel title="Tokens and estimated cost" actions={<Legend items={[{ label: "Tokens", color: "#f7b52c" }, { label: "Estimated cost", color: "#38b0ff" }]} />}><TokensAndCost data={d.daily} /></Panel>
            <div className="grid gap-4 2xl:grid-cols-2">
              <Panel flush title="By agent"><Table caption="Cost by agent" rows={d.agents} rowKey={(a) => a.agent_id} href={(a) => `/agents/${a.agent_id}`} columns={costColumns<AgentTotals>({ key: "n", header: "Agent", cell: (a) => <span className="font-medium">{a.name}</span> })} /></Panel>
              <Panel flush title="By model"><Table caption="Cost by model" rows={d.models} rowKey={(m) => m.provider + m.model} columns={costColumns<ModelTotals>({ key: "n", header: "Model", cell: (m) => <span className="font-medium">{m.model}</span> })} /></Panel>
            </div>
            <p className="text-[13px] text-mute">Costs are estimates: reported tokens multiplied by price table {d.price_version ? `version ${d.price_version.number}` : "(none)"}. Each run keeps the version it was priced with. Your provider&rsquo;s invoice is the real figure.</p>
          </div>
        );
      }}
    </Async>
  );
}

function ReliabilityView({ range }: { range: { start: string; end: string } }) {
  const { p } = useSession();
  const data = useApi<Reliability>(p("/analytics/reliability" + query(range)));
  const taxonomy = useApi<Taxon[]>(p("/taxonomy"));
  return (
    <Async resource={data}>
      {(d) => !d.totals.runs ? <div className="panel"><Empty title="No runs in this period" /></div> : (
        <div className="space-y-4">
          <div className="grid gap-4 xl:grid-cols-2">
            <Panel title="Why runs fail">{d.failures.length ? <FailureDonut data={d.failures} centre={integer(d.totals.failed)} sub="failed runs" /> : <p className="text-sm text-soft">No failures.</p>}</Panel>
            <Panel title="Time per run" actions={<Legend items={[{ label: "Median", color: "#38b0ff" }, { label: "95th percentile", color: "#b06bff", dashed: true }]} />}><LatencyLines data={d.daily ?? []} /></Panel>
          </div>
          <div className="grid gap-4 xl:grid-cols-2">
            <Panel flush title="Tools" note="Highest error rate first"><Table caption="Tools" rows={d.tools} rowKey={(t) => t.tool} href={(t) => `/traces?tool=${t.tool}`} columns={[{ key: "t", header: "Tool", cell: (t) => <code className="text-[13px]">{t.tool}</code> }, { key: "c", header: "Calls", align: "right", cell: (t) => integer(t.calls) }, { key: "e", header: "Errors", align: "right", cell: (t) => t.errors }, { key: "r", header: "Error rate", cell: (t) => <span className="flex min-w-32 items-center gap-2.5"><Meter value={t.error_rate} tone="crimson" label={`${t.tool} error rate`} /><span className="num w-12 text-right text-[13px]">{percent(t.error_rate)}</span></span> }, { key: "l", header: "Mean time", align: "right", hide: "sm", cell: (t) => duration(t.latency_mean_ms) }]} /></Panel>
            <Panel title="Where the time goes" note="Share of recorded step time"><ul className="space-y-4">{d.stages.map((s) => <li key={s.stage}><div className="mb-1.5 flex justify-between text-[13px]"><span>{title(s.stage)}</span><span className="num">{percent(s.share)}<span className="text-mute">, {duration(s.mean_ms)} each</span></span></div><Meter value={s.share} tone="violet" label={`${s.stage} share of time`} /></li>)}</ul></Panel>
          </div>
          <Panel flush title="By agent version" note="Look here after a change: did the new version help?"><Table caption="Agent versions" rows={d.versions} rowKey={(v) => v.version_id} columns={[{ key: "a", header: "Agent", cell: (v) => <span><span className="font-medium">{v.agent}</span> version {v.version}<span className="block text-[13px] text-mute">{v.note}</span></span> }, { key: "r", header: "Runs", align: "right", cell: (v) => integer(v.runs) }, { key: "s", header: "Success", align: "right", cell: (v) => percent(v.success_rate) }, { key: "i", header: "95% interval", align: "right", hide: "sm", cell: (v) => (v.success_interval ? `${percent(v.success_interval[0], 0)} to ${percent(v.success_interval[1], 0)}` : "n/a") }, { key: "l", header: "P50 time", align: "right", hide: "md", cell: (v) => duration(v.latency_p50_ms) }, { key: "c", header: "Est. per success", align: "right", hide: "md", cell: (v) => money(v.cost_per_success_usd) }]} /></Panel>
          <Panel title="How failures are sorted" note="Fixed rules read the trace. No model is involved, and every label names its evidence.">
            <dl className="grid gap-x-8 gap-y-4 md:grid-cols-2">{taxonomy.data?.map((t) => <div key={t.key}><dt className="flex items-center gap-2 text-sm font-medium">{t.name}<Badge>{title(t.stage)}</Badge></dt><dd className="mt-0.5 text-[13px] text-soft">{t.description} <span className="text-mute">{t.suggestion}</span></dd></div>)}</dl>
          </Panel>
        </div>
      )}
    </Async>
  );
}

export default function AnalyticsPage() {
  const [f, set] = useQueryState({ tab: "cost", days: "30" });
  const range = useRange(f.days);
  return (
    <>
      <PageHeader title="Analytics" subtitle="What runs cost, and what makes them fail" actions={<RangePicker value={f.days} onChange={(days) => set({ days })} />} />
      <div className="mb-4"><Tabs label="Analytics sections" value={f.tab} onChange={(tab) => set({ tab })} items={[{ id: "cost", label: "Cost" }, { id: "reliability", label: "Reliability" }]} /></div>
      {f.tab === "cost" ? <CostView range={range} /> : <ReliabilityView range={range} />}
    </>
  );
}
