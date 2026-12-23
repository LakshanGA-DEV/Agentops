"use client";

import type { ReactNode } from "react";
import {
  Area, AreaChart, Bar, BarChart, CartesianGrid, ComposedChart, Line, Pie, PieChart, PolarAngleAxis, PolarGrid, Radar, RadarChart,
  ResponsiveContainer, Tooltip, XAxis, YAxis, type TooltipContentProps,
} from "recharts";
import { compact, dayLabel, money, percent, points } from "@/lib/format";
import { useReducedMotion } from "@/lib/hooks";
import type { Comparison, Daily, FailureShare } from "@/lib/types";
import { cx } from "./ui";

/** Series colours, in a fixed order. Each series also has its own legend label, so colour is never the only cue. */
export const SERIES = ["#f7b52c", "#ff5c9d", "#38b0ff", "#b06bff", "#2fe08a", "#ff8a2b", "#8f8ba6"];
// Lines are not animated: the animation restarts on every refresh, and a page that polls would never show them.
const AXIS = { stroke: "#3a3649", tick: { fill: "#a7a4b8", fontSize: 12 }, tickLine: false, axisLine: false } as const;

export function Legend({ items }: { items: { label: string; color: string; dashed?: boolean }[] }) {
  return (
    <ul className="flex flex-wrap gap-x-4 gap-y-1 text-[13px] text-soft">
      {items.map((i) => (
        <li key={i.label} className="flex items-center gap-2">
          <span aria-hidden className={cx("size-2.5 rounded-[3px]", i.dashed && "border border-dashed")} style={i.dashed ? { borderColor: i.color } : { background: i.color }} />{i.label}
        </li>
      ))}
    </ul>
  );
}

function Tip({ active, payload, label, format }: TooltipContentProps & { format: (name: string, value: number) => string }) {
  if (!active || !payload?.length) return null;
  return (
    <div className="rounded-md border border-line-strong bg-raised px-3 py-2 text-[13px] shadow-dialog">
      {label !== undefined && <p className="mb-1 text-mute">{label}</p>}
      {payload.filter((x) => x.value !== null && x.value !== undefined).map((x) => (
        <p key={String(x.dataKey ?? x.name)} className="num flex items-center justify-between gap-5">
          <span className="flex items-center gap-2 text-soft"><span aria-hidden className="size-2 rounded-[2px]" style={{ background: x.color ?? (x.payload as { fill?: string })?.fill }} />{x.name}</span>
          <span>{format(String(x.name), Number(x.value))}</span>
        </p>
      ))}
    </div>
  );
}

/** Charts are pictures, so each one also carries its data as a table for screen readers. */
function Frame({ label, height, children, table }: { label: string; height: number; children: ReactNode; table: { head: string[]; rows: (string | number)[][] } }) {
  return (
    <figure className="min-w-0">
      <div aria-hidden style={{ height }}>
        <ResponsiveContainer width="100%" height="100%" initialDimension={{ width: 480, height }}>{children as never}</ResponsiveContainer>
      </div>
      <figcaption className="sr-only">
        <table>
          <caption>{label}</caption>
          <thead><tr>{table.head.map((h) => <th key={h} scope="col">{h}</th>)}</tr></thead>
          <tbody>{table.rows.map((r, i) => <tr key={i}>{r.map((c, j) => <td key={j}>{c}</td>)}</tr>)}</tbody>
        </table>
      </figcaption>
    </figure>
  );
}

export function RunTrend({ data, height = 210 }: { data: Daily[]; height?: number }) {
  const animate = !useReducedMotion();
  const rows = data.map((d) => ({ ...d, day: dayLabel(d.date) }));
  return (
    <Frame label="Runs per day" height={height} table={{ head: ["Day", "Passed", "Failed"], rows: rows.map((r) => [r.day, r.successful, r.failed]) }}>
      <AreaChart data={rows} margin={{ top: 8, right: 10, bottom: 0, left: -12 }} accessibilityLayer={false}>
        <defs>
          <linearGradient id="fill-gold" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="#f7b52c" stopOpacity={0.5} /><stop offset="1" stopColor="#f7b52c" stopOpacity={0.02} /></linearGradient>
          <linearGradient id="fill-crimson" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="#ff3b52" stopOpacity={0.5} /><stop offset="1" stopColor="#ff3b52" stopOpacity={0.02} /></linearGradient>
        </defs>
        <CartesianGrid stroke="#23212f" vertical={false} />
        <XAxis dataKey="day" {...AXIS} minTickGap={18} />
        <YAxis {...AXIS} allowDecimals={false} tickFormatter={compact} width={48} />
        <Tooltip cursor={{ stroke: "#56516b" }} content={(props) => <Tip {...props} format={(_, v) => compact(v)} />} />
        <Area type="monotone" dataKey="successful" name="Passed" stroke="#f7b52c" strokeWidth={2} fill="url(#fill-gold)" dot={rows.length < 32 && { r: 2.5, fill: "#ffd76a", strokeWidth: 0 }} isAnimationActive={animate} animationDuration={600} />
        <Area type="monotone" dataKey="failed" name="Failed" stroke="#ff3b52" strokeWidth={2} fill="url(#fill-crimson)" dot={rows.length < 32 && { r: 2.5, fill: "#ff3b52", strokeWidth: 0 }} isAnimationActive={animate} animationDuration={600} />
      </AreaChart>
    </Frame>
  );
}

export function TokensAndCost({ data, height = 280 }: { data: Daily[]; height?: number }) {
  const animate = !useReducedMotion();
  const rows = data.map((d) => ({ ...d, day: dayLabel(d.date) }));
  return (
    <Frame label="Tokens and estimated cost per day" height={height} table={{ head: ["Day", "Tokens", "Estimated cost"], rows: rows.map((r) => [r.day, r.tokens, money(r.cost_usd)]) }}>
      <ComposedChart data={rows} margin={{ top: 8, right: 0, bottom: 0, left: -6 }} accessibilityLayer={false}>
        <defs><linearGradient id="fill-tokens" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="#f7b52c" stopOpacity={0.4} /><stop offset="1" stopColor="#f7b52c" stopOpacity={0.02} /></linearGradient></defs>
        <CartesianGrid stroke="#23212f" vertical={false} />
        <XAxis dataKey="day" {...AXIS} minTickGap={18} />
        <YAxis yAxisId="a" {...AXIS} tick={{ fill: "#ffd76a", fontSize: 12 }} tickFormatter={compact} width={54} />
        <YAxis yAxisId="b" orientation="right" {...AXIS} tick={{ fill: "#7accff", fontSize: 12 }} tickFormatter={(v: number) => money(v)} width={62} />
        <Tooltip cursor={{ stroke: "#56516b" }} content={(props) => <Tip {...props} format={(n, v) => (n === "Tokens" ? compact(v) : money(v))} />} />
        <Area yAxisId="a" type="monotone" dataKey="tokens" name="Tokens" stroke="#f7b52c" strokeWidth={2} fill="url(#fill-tokens)" isAnimationActive={animate} animationDuration={600} />
        <Line yAxisId="b" type="monotone" dataKey="cost_usd" name="Estimated cost" stroke="#38b0ff" strokeWidth={2} dot={false} connectNulls={false} isAnimationActive={false} />
      </ComposedChart>
    </Frame>
  );
}

/** Success rate over time for one or more series. Days without scored runs leave a gap instead of a zero. */
export function RateLines({ series, height = 220 }: { series: { name: string; data: Daily[] }[]; height?: number }) {
  const rows = (series[0]?.data ?? []).map((d, i) => ({ day: dayLabel(d.date), ...Object.fromEntries(series.map((s) => [s.name, s.data[i]?.success_rate ?? null])) }));
  return (
    <Frame label="Success rate per day" height={height} table={{ head: ["Day", ...series.map((s) => s.name)], rows: rows.map((r) => [r.day, ...series.map((s) => percent((r as Record<string, unknown>)[s.name] as number | null))]) }}>
      <ComposedChart data={rows} margin={{ top: 8, right: 10, bottom: 0, left: -8 }} accessibilityLayer={false}>
        <CartesianGrid stroke="#23212f" vertical={false} />
        <XAxis dataKey="day" {...AXIS} minTickGap={18} />
        <YAxis {...AXIS} domain={[0, 1]} ticks={[0, 0.25, 0.5, 0.75, 1]} tickFormatter={(v: number) => percent(v, 0)} width={48} />
        <Tooltip cursor={{ stroke: "#56516b" }} content={(props) => <Tip {...props} format={(_, v) => percent(v)} />} />
        {series.map((s, i) => <Line key={s.name} type="linear" dataKey={s.name} stroke={SERIES[i % SERIES.length]} strokeWidth={2} dot={{ r: 2.5, strokeWidth: 0, fill: SERIES[i % SERIES.length] }} connectNulls isAnimationActive={false} />)}
      </ComposedChart>
    </Frame>
  );
}

export function LatencyLines({ data, height = 220 }: { data: Daily[]; height?: number }) {
  const rows = data.map((d) => ({ day: dayLabel(d.date), Median: d.latency_p50_ms, "95th percentile": d.latency_p95_ms }));
  const show = (v: number) => (v >= 1000 ? `${(v / 1000).toFixed(1)} s` : `${Math.round(v)} ms`);
  return (
    <Frame label="Latency per day" height={height} table={{ head: ["Day", "Median", "95th percentile"], rows: rows.map((r) => [r.day, r.Median ?? "n/a", r["95th percentile"] ?? "n/a"]) }}>
      <ComposedChart data={rows} margin={{ top: 8, right: 10, bottom: 0, left: 0 }} accessibilityLayer={false}>
        <CartesianGrid stroke="#23212f" vertical={false} />
        <XAxis dataKey="day" {...AXIS} minTickGap={18} />
        <YAxis {...AXIS} tickFormatter={show} width={56} />
        <Tooltip cursor={{ stroke: "#56516b" }} content={(props) => <Tip {...props} format={(_, v) => show(v)} />} />
        <Line dataKey="95th percentile" stroke="#b06bff" strokeWidth={2} strokeDasharray="5 4" dot={false} connectNulls isAnimationActive={false} />
        <Line dataKey="Median" stroke="#38b0ff" strokeWidth={2} dot={false} connectNulls isAnimationActive={false} />
      </ComposedChart>
    </Frame>
  );
}

const FAILURE_COLORS = ["#ff3b52", "#f7b52c", "#38b0ff", "#b06bff", "#8f8ba6"];

export function FailureDonut({ data, centre, sub }: { data: FailureShare[]; centre: string; sub: string }) {
  const animate = !useReducedMotion();
  const top = data.slice(0, 4);
  const rest = data.slice(4);
  const rows = [...top, ...(rest.length ? [{ category: "other", name: "Other", count: rest.reduce((n, r) => n + r.count, 0), share: rest.reduce((n, r) => n + r.share, 0) }] : [])]
    .map((r, i) => ({ ...r, fill: FAILURE_COLORS[i] }));
  return (
    <div className="grid items-center gap-5 sm:grid-cols-[150px_1fr]">
      <div className="relative mx-auto size-[150px]">
        <Frame label="Failures by category" height={150} table={{ head: ["Category", "Runs", "Share"], rows: rows.map((r) => [r.name, r.count, percent(r.share)]) }}>
          <PieChart accessibilityLayer={false}>
            <Pie data={rows} dataKey="count" nameKey="name" innerRadius={52} outerRadius={70} paddingAngle={2.5} startAngle={90} endAngle={-270} stroke="none" isAnimationActive={animate} animationDuration={600} />
            <Tooltip content={(props) => <Tip {...props} label={undefined} format={(_, v) => `${v} runs`} />} />
          </PieChart>
        </Frame>
        <p className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center text-center"><span className="num text-xl font-semibold">{centre}</span><span className="text-xs text-mute">{sub}</span></p>
      </div>
      <ul className="min-w-0 space-y-2 text-[13px]" aria-hidden>
        {rows.map((r) => (
          <li key={r.category} className="flex items-center gap-2.5"><span className="size-2.5 shrink-0 rounded-full" style={{ background: r.fill }} /><span className="min-w-0 flex-1 truncate text-soft">{r.name}</span><span className="num">{percent(r.share)}</span></li>
        ))}
      </ul>
    </div>
  );
}

export function Histogram({ data, height = 180 }: { data: { from: number; to: number; count: number }[]; height?: number }) {
  const animate = !useReducedMotion();
  const rows = data.map((d) => ({ range: `${d.from.toFixed(1)}–${d.to.toFixed(1)}`, count: d.count }));
  return (
    <Frame label="Distribution of scores" height={height} table={{ head: ["Score", "Evaluations"], rows: rows.map((r) => [r.range, r.count]) }}>
      <BarChart data={rows} margin={{ top: 8, right: 4, bottom: 0, left: -12 }} accessibilityLayer={false}>
        <defs><linearGradient id="fill-bar" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="#ffd76a" /><stop offset="1" stopColor="#c47a0c" /></linearGradient></defs>
        <CartesianGrid stroke="#23212f" vertical={false} />
        <XAxis dataKey="range" {...AXIS} tick={{ fill: "#a7a4b8", fontSize: 11 }} />
        <YAxis {...AXIS} allowDecimals={false} tickFormatter={compact} width={48} />
        <Tooltip cursor={{ fill: "rgb(255 255 255 / 0.04)" }} content={(props) => <Tip {...props} format={(_, v) => compact(v)} />} />
        <Bar dataKey="count" name="Evaluations" fill="url(#fill-bar)" radius={[3, 3, 0, 0]} isAnimationActive={animate} animationDuration={500} />
      </BarChart>
    </Frame>
  );
}

/** Each axis is scaled so that the best configuration touches the edge. Raw values are in the table beside it. */
export function ProfileRadar({ axes, series, height = 270 }: { axes: string[]; series: { name: string; values: (number | null)[] }[]; height?: number }) {
  const animate = !useReducedMotion();
  const rows = axes.map((axis, i) => ({ axis, ...Object.fromEntries(series.map((s) => [s.name, s.values[i] ?? 0])) }));
  return (
    <Frame label="Relative profile" height={height} table={{ head: ["Measure", ...series.map((s) => s.name)], rows: rows.map((r) => Object.values(r).map((v: unknown) => (typeof v === "number" ? v.toFixed(2) : String(v)))) }}>
      <RadarChart data={rows} outerRadius="72%" accessibilityLayer={false}>
        <PolarGrid stroke="#3a3649" />
        <PolarAngleAxis dataKey="axis" tick={{ fill: "#c0bed0", fontSize: 12 }} />
        {series.map((s, i) => <Radar key={s.name} dataKey={s.name} stroke={SERIES[i % SERIES.length]} strokeWidth={2} fill={SERIES[i % SERIES.length]} fillOpacity={0.12} isAnimationActive={animate} />)}
        <Tooltip content={(props) => <Tip {...props} format={(_, v) => v.toFixed(2)} />} />
      </RadarChart>
    </Frame>
  );
}

/** Success rates with 95% intervals. Overlapping whiskers are the point: they show what the data cannot separate. */
export function IntervalPlot({ rows }: { rows: { label: string; value: number | null; interval: [number, number] | null }[] }) {
  return (
    <div>
      <ul className="space-y-3.5">
        {rows.map((r, i) => (
          <li key={r.label} className="grid grid-cols-[minmax(90px,170px)_1fr_112px] items-center gap-3 text-[13px]">
            <span className="truncate" title={r.label}>{r.label}</span>
            <span aria-hidden className="relative h-6 rounded-sm bg-[linear-gradient(90deg,#23212f_1px,transparent_1px)] bg-[length:25%_100%]">
              {r.interval && <span className="absolute top-1/2 h-[5px] -translate-y-1/2 rounded-full opacity-45" style={{ left: `${r.interval[0] * 100}%`, width: `${Math.max(0.6, (r.interval[1] - r.interval[0]) * 100)}%`, background: SERIES[i % SERIES.length] }} />}
              {r.value !== null && <span className="absolute top-1/2 size-3 -translate-1/2 rounded-full border-2 border-void" style={{ left: `${r.value * 100}%`, background: SERIES[i % SERIES.length] }} />}
            </span>
            <span className="num text-right"><span className="font-semibold">{percent(r.value)}</span>{r.interval && <span className="block text-xs text-mute">{percent(r.interval[0], 0)} to {percent(r.interval[1], 0)}</span>}</span>
          </li>
        ))}
      </ul>
      <div aria-hidden className="mt-1.5 grid grid-cols-[minmax(90px,170px)_1fr_112px] gap-3 text-xs text-mute"><span /><span className="flex justify-between"><span>0%</span><span>50%</span><span>100%</span></span><span /></div>
    </div>
  );
}

export type Difference = Pick<Comparison, "candidate" | "baseline" | "difference" | "low" | "high" | "better" | "worse" | "equal" | "tasks" | "distinguishable"> & { conclusion?: string };

export function DifferencePlot({ rows }: { rows: Difference[] }) {
  const reach = Math.max(0.05, ...rows.flatMap((r) => [Math.abs(r.low), Math.abs(r.high)])) * 1.1;
  const at = (v: number) => `${((v + reach) / (2 * reach)) * 100}%`;
  return (
    <ul className="space-y-4">
      {rows.map((r, i) => (
        <li key={i}>
          <div className="mb-1.5 flex flex-wrap items-baseline justify-between gap-2 text-[13px]"><span><strong className="font-semibold">{r.candidate}</strong><span className="text-mute"> compared with {r.baseline}</span></span><span className="num font-semibold">{points(r.difference)}</span></div>
          <div aria-hidden className="relative h-6 rounded-sm bg-white/3">
            <span className="absolute inset-y-0 left-1/2 w-px bg-line-strong" />
            <span className={cx("absolute top-1/2 h-[5px] -translate-y-1/2 rounded-full", r.distinguishable ? (r.difference > 0 ? "bg-mint/60" : "bg-crimson/60") : "bg-slate/50")} style={{ left: at(r.low), width: `${((r.high - r.low) / (2 * reach)) * 100}%` }} />
            <span className={cx("absolute top-1/2 size-3 -translate-1/2 rounded-full border-2 border-void", r.distinguishable ? (r.difference > 0 ? "bg-mint" : "bg-crimson") : "bg-soft")} style={{ left: at(r.difference) }} />
          </div>
          <p className="mt-1.5 text-[13px] text-soft">
            {r.conclusion ? `${r.conclusion} 95% interval ${points(r.low)} to ${points(r.high)}.` : r.distinguishable ? `The interval, ${points(r.low)} to ${points(r.high)}, leaves out zero.` : `The interval, ${points(r.low)} to ${points(r.high)}, includes zero, so this data cannot tell them apart.`}
            <span className="text-mute"> Better on {r.better}, worse on {r.worse} and equal on {r.equal} of {r.tasks} tasks.</span>
          </p>
        </li>
      ))}
    </ul>
  );
}
