"use client";

import { DifferencePlot, IntervalPlot, Legend, ProfileRadar, SERIES } from "./charts";
import { Code, Meter, Notice, Panel, Table } from "./ui";
import { duration, integer, money, percent, pretty, title } from "@/lib/format";
import type { BenchmarkResults } from "@/lib/types";

const best = (values: (number | null)[], low = false) => { const known = values.filter((v): v is number => v !== null && v > 0); if (!known.length) return values.map(() => null); const top = low ? Math.min(...known) : Math.max(...known); return values.map((v) => (v === null ? null : v === 0 ? (low ? 1 : 0) : low ? top / v : v / top)); };

/** Results of a benchmark. Measured, derived and estimated figures are labelled as such. */
export function BenchmarkView({ results: r }: { results: BenchmarkResults }) {
  const c = r.configurations;
  const axes: [string, (number | null)[]][] = [
    ["Success", best(c.map((x) => x.metrics.measured.success_rate))], ["Steadiness", best(c.map((x) => Object.values(x.metrics.derived.pass_hat_k).at(-1) ?? null))],
    ["Speed", best(c.map((x) => x.metrics.measured.latency_p50_ms), true)], ["Low cost", best(c.map((x) => x.metrics.estimated.cost_usd === null ? null : x.metrics.estimated.cost_usd / Math.max(1, x.metrics.ended)), true)],
    ["Tool success", best(c.map((x) => x.metrics.measured.tool_success_rate))],
  ];
  const ks = [...new Set(c.flatMap((x) => Object.keys(x.metrics.derived.pass_hat_k)))];
  const changed = c.filter((x) => x.changes?.length);
  return (
    <div className="space-y-4">
      <div className="grid gap-4 xl:grid-cols-[minmax(0,1.4fr)_minmax(0,1fr)]">
        <Panel title="Success rate" note="Measured, with 95% intervals over tasks. Overlap means the data may not separate them."><IntervalPlot rows={c.map((x) => ({ label: x.label, value: x.metrics.measured.success_rate, interval: x.metrics.derived.success_interval }))} /></Panel>
        <Panel title="Profile" note="Relative to the best on each axis. The table has the raw values." actions={<Legend items={c.map((x, i) => ({ label: x.label, color: SERIES[i % SERIES.length]! }))} />}><ProfileRadar axes={axes.map((a) => a[0])} series={c.map((x, i) => ({ name: x.label, values: axes.map((a) => a[1][i] ?? null) }))} height={250} /></Panel>
      </div>
      {r.comparisons.length > 0 && <Panel title="Difference from the baseline" note="Paired by task, in percentage points"><DifferencePlot rows={r.comparisons} /></Panel>}
      <Panel flush title="All figures">
        <Table caption="Results by configuration" rows={c} rowKey={(x) => x.id} columns={[
          { key: "l", header: "Configuration", cell: (x) => <span><span className="block font-medium">{x.label}</span><span className="text-[13px] text-mute">{x.endpoint ? "Your own agent, over HTTP" : <>{x.model} · {title(x.architecture ?? "")}</>}</span></span> },
          { key: "s", header: "Success", align: "right", cell: (x) => percent(x.metrics.measured.success_rate) }, { key: "n", header: "Scored", align: "right", cell: (x) => integer(x.metrics.scored) },
          { key: "p", header: "P50 time", align: "right", cell: (x) => duration(x.metrics.measured.latency_p50_ms) }, { key: "q", header: "P95 time", align: "right", hide: "md", cell: (x) => duration(x.metrics.measured.latency_p95_ms) },
          { key: "t", header: "Tokens", align: "right", hide: "lg", cell: (x) => (x.metrics.measured.input_tokens === null ? "n/a" : integer(x.metrics.measured.input_tokens + (x.metrics.measured.output_tokens ?? 0))) },
          { key: "r", header: "Retries", align: "right", hide: "lg", cell: (x) => x.metrics.measured.retries }, { key: "o", header: "Same answer", align: "right", hide: "lg", cell: (x) => percent(x.metrics.derived.output_consistency, 0) },
          { key: "c", header: "Est. cost", align: "right", cell: (x) => money(x.metrics.estimated.cost_usd) }, { key: "e", header: "Est. per success", align: "right", hide: "md", cell: (x) => money(x.metrics.estimated.cost_per_success_usd) },
        ]} />
      </Panel>
      <div className="grid gap-4 xl:grid-cols-2">
        {ks.length > 1 && <Panel flush title="Chance that every one of k tries succeeds" note="pass^k. It falls quickly for agents that only succeed sometimes.">
          <Table caption="pass^k" rows={c} rowKey={(x) => x.id} columns={[{ key: "l", header: "Configuration", cell: (x) => x.label }, ...ks.map((k) => ({ key: k, header: `k = ${k}`, align: "right" as const, cell: (x: (typeof c)[number]) => percent(x.metrics.derived.pass_hat_k[k], 0) }))]} />
        </Panel>}
        <Panel title="By task type"><div className="space-y-5">{r.categories.map((cat) => <div key={cat.category}><h3 className="mb-2 text-[13px] text-soft">{title(cat.category)}</h3><ul className="space-y-2">{c.map((x) => <li key={x.id} className="grid grid-cols-[minmax(80px,140px)_1fr_48px] items-center gap-3 text-[13px]"><span className="truncate" title={x.label}>{x.label}</span><Meter value={cat.rates[x.label] ?? null} label={`${x.label}, ${cat.category}`} /><span className="num text-right">{percent(cat.rates[x.label], 0)}</span></li>)}</ul></div>)}</div></Panel>
      </div>
      {changed.length > 0 && <Panel title="What was changed" note="Settings that differ from the baseline">
        <ul className="space-y-3 text-sm">{changed.map((x) => <li key={x.id}><span className="font-medium">{x.label}</span><ul className="mt-1 space-y-1 text-[13px] text-soft">{x.changes.map((d) => <li key={d.setting}>{title(d.setting)}: {typeof d.from === "object" ? <details className="inline-block align-top"><summary className="text-gold-hi">changed</summary><Code text={`${pretty(d.from)}\n\nbecame\n\n${pretty(d.to)}`} max="14rem" /></details> : <><code>{String(d.from ?? "none")}</code> to <code>{String(d.to ?? "none")}</code></>}</li>)}</ul>{x.changes.length > 1 && <p className="mt-1 text-[13px] text-gold-hi">{x.changes.length} settings changed, so their effects cannot be told apart.</p>}</li>)}</ul>
      </Panel>}
      <Notice><ul className="list-disc space-y-1 pl-4">{r.notes.map((n) => <li key={n}>{n}</li>)}</ul></Notice>
    </div>
  );
}
