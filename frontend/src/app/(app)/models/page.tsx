"use client";

import { Cpu } from "lucide-react";
import Link from "next/link";
import { IntervalPlot, Legend, RateLines, SERIES } from "@/components/charts";
import { RangePicker, useRange } from "@/components/range";
import { PageHeader } from "@/components/shell";
import { Async, ButtonLink, Empty, Meter, Notice, Panel, SyntheticBadge, Table } from "@/components/ui";
import { query } from "@/lib/api";
import { compact, duration, integer, money, percent, title } from "@/lib/format";
import { useApi, useQueryState } from "@/lib/hooks";
import { useSession } from "@/lib/session";
import type { Daily, ModelTotals } from "@/lib/types";

interface Models { models: ModelTotals[]; categories: Record<string, Record<string, number>>; daily: Record<string, Daily[]>; note: string }

export default function ModelsPage() {
  const { p } = useSession();
  const [f, set] = useQueryState({ days: "30" });
  const range = useRange(f.days);
  const models = useApi<Models>(p("/analytics/models" + query(range)));
  return (
    <>
      <PageHeader title="Models" subtitle="How agents did with each model in real use" actions={<RangePicker value={f.days} onChange={(days) => set({ days })} />} />
      <Async resource={models}>
        {(d) => !d.models.length ? <div className="panel"><Empty icon={Cpu} title="No model was used in this period" action={<ButtonLink href="/agents" variant="primary">Run an agent</ButtonLink>} /></div> : (
          <div className="space-y-4">
            <Notice tone="gold" title="Not a controlled comparison" action={<ButtonLink small href="/lab/compare">Compare models fairly</ButtonLink>}>{d.note} These figures describe whole agents. Use a <Link href="/benchmarks/new" className="text-gold-hi underline underline-offset-4">benchmark</Link> to change only the model.</Notice>
            <div className="grid gap-4 xl:grid-cols-2">
              <Panel title="Success rate" note="95% intervals"><IntervalPlot rows={d.models.map((m) => ({ label: m.model, value: m.success_rate, interval: m.success_interval }))} /></Panel>
              <Panel title="Success rate per day" actions={<Legend items={d.models.map((m, i) => ({ label: m.model, color: SERIES[i % SERIES.length]! }))} />}><RateLines series={d.models.map((m) => ({ name: m.model, data: d.daily[m.model] ?? [] }))} /></Panel>
            </div>
            <Panel flush title="All models">
              <Table caption="Models" rows={d.models} rowKey={(m) => m.provider + m.model} href={(m) => `/traces?model=${encodeURIComponent(m.model)}`} columns={[
                { key: "m", header: "Model", cell: (m) => <span className="flex items-center gap-2 font-medium">{m.model}{m.synthetic && <SyntheticBadge />}</span> }, { key: "r", header: "Runs", align: "right", cell: (m) => compact(m.runs) },
                { key: "s", header: "Success", align: "right", cell: (m) => percent(m.success_rate) }, { key: "l", header: "P50 time", align: "right", cell: (m) => duration(m.latency_p50_ms) }, { key: "l2", header: "P95 time", align: "right", hide: "md", cell: (m) => duration(m.latency_p95_ms) },
                { key: "t", header: "Tokens", align: "right", hide: "md", cell: (m) => (m.input_tokens === null ? "n/a" : compact(m.input_tokens + (m.output_tokens ?? 0))) }, { key: "x", header: "Retries", align: "right", hide: "lg", cell: (m) => integer(m.retries) },
                { key: "c", header: "Est. cost", align: "right", cell: (m) => money(m.cost_usd) }, { key: "c2", header: "Est. per success", align: "right", hide: "lg", cell: (m) => money(m.cost_per_success_usd) },
              ]} />
            </Panel>
            <Panel title="By task type"><div className="grid gap-x-8 gap-y-6 md:grid-cols-2 xl:grid-cols-3">{Object.entries(d.categories).map(([model, rates]) => <div key={model}><h3 className="mb-3 text-sm font-medium">{model}</h3><ul className="space-y-2.5">{Object.entries(rates).map(([c, r]) => <li key={c} className="grid grid-cols-[100px_1fr_44px] items-center gap-3 text-[13px]"><span className="truncate text-soft">{title(c)}</span><Meter value={r} label={`${model}, ${c}`} /><span className="num text-right">{percent(r, 0)}</span></li>)}</ul></div>)}</div></Panel>
          </div>
        )}
      </Async>
    </>
  );
}
