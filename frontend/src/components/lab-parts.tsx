"use client";

import { useState } from "react";
import { DifferencePlot, IntervalPlot, Legend, SERIES } from "./charts";
import { Async, Badge, Code, cx, Empty, Fact, Meter, Notice, Panel, Skeleton, Status, SyntheticBadge, Table, type Column } from "./ui";
import { query } from "@/lib/api";
import { ago, duration, integer, money, percent, points, pretty, title } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import { LANGUAGE } from "@/lib/lab";
import { useSession } from "@/lib/session";
import type { LabCalibration, LabClassification, LabComparison, LabCriterion, LabEvaluation, LabEvaluationRow, LabGroup, LabIntegrity, LabInterval, LabSummary } from "@/lib/types";

/** Intervals arrive as an object. A missing bound means that there were too few tasks. */
export const pair = (i: LabInterval | null | undefined): [number, number] | null => (i && i.low !== null && i.high !== null ? [i.low, i.high] : null);
export const span = (i: LabInterval | null | undefined) => { const x = pair(i); return x ? `${percent(x[0], 0)} to ${percent(x[1], 0)}` : "Too few tasks"; };
const fixed = (v: number | null | undefined, digits = 3) => (v === null || v === undefined ? "n/a" : v.toFixed(digits));

export function EvaluationTable({ rows, showModel = true, brief, empty }: { rows: LabEvaluationRow[]; showModel?: boolean; brief?: boolean; empty?: React.ReactNode }) {
  const columns: Column<LabEvaluationRow>[] = [
    { key: "n", header: showModel ? "Model and dataset" : "Dataset", cell: (e) => <span><span className="flex items-center gap-2 font-medium">{showModel ? e.model_name : e.protocol.dataset}{e.synthetic && <SyntheticBadge />}</span>{showModel && <span className="block text-[13px] text-mute">{e.protocol.dataset} v{e.protocol.dataset_version}</span>}</span> },
    { key: "s", header: "State", cell: (e) => (["queued", "running"].includes(e.status) ? <Status value="running" /> : <Status value={e.status} />) },
    { key: "r", header: "Success", align: "right", cell: (e) => <span>{percent(e.rate)}<span className="block text-xs text-mute">{e.rate === null ? "" : span(e.interval)}</span></span> },
    { key: "t", header: "Tasks", align: "right", hide: "sm", cell: (e) => integer(e.interval?.n_tasks ?? e.protocol.cases) }, { key: "i", header: "Trials", align: "right", hide: "md", cell: (e) => e.trials },
    { key: "l", header: "Median time", align: "right", hide: "lg", cell: (e) => duration(e.latency_median_ms) }, { key: "c", header: "Est. cost", align: "right", hide: "md", cell: (e) => money(e.cost_usd) },
    { key: "v", header: "Threshold", hide: "lg", cell: (e) => <Status value={e.verdict || "none"} /> }, { key: "d", header: "When", hide: "sm", cell: (e) => <span className="whitespace-nowrap text-mute">{ago(e.created_at)}</span> },
  ];
  return <Table caption="Model evaluations" rows={rows} rowKey={(e) => e.id} href={(e) => `/lab/evaluations/${e.id}`} columns={brief ? columns.filter((c) => ["n", "s", "r", "t", "d"].includes(c.key)) : columns} empty={empty ?? <Empty title="No evaluations yet" />} />;
}

export function IntegrityPanel({ datasetId, versionId }: { datasetId: string; versionId?: string }) {
  const { p } = useSession();
  const checks = useApi<LabIntegrity>(p(`/lab/benchmarks/${datasetId}/integrity${query({ version_id: versionId })}`));
  return (
    <Async resource={checks} skeleton={<Skeleton className="h-72" />}>
      {(d) => (
        <Panel title="Integrity checks" note={`Run just now on ${integer(d.cases)} cases`}>
          <ul className="divide-y divide-line">{d.checks.map((c) => (
            <li key={c.key} className="grid gap-x-4 gap-y-1 py-3 sm:grid-cols-[210px_150px_1fr]">
              <span className="text-sm font-medium">{c.title}</span><span><Status value={c.status} /></span>
              <span className="text-[13px] text-soft">{c.detail}{c.items.length > 0 && <details className="mt-1"><summary className="text-gold-hi">Show {c.items.length}</summary><Code text={c.items.map(pretty).join("\n")} max="14rem" /></details>}</span>
            </li>))}</ul>
          <p className="mt-3 text-[13px] text-mute">These checks compare text inside this project. They cannot prove that a model never saw a question during training.</p>
        </Panel>
      )}
    </Async>
  );
}

const shown = (c: LabCriterion, v: number | null) => (v === null ? "n/a" : c.metric.endsWith("_ms") ? duration(v) : c.metric.endsWith("rate") ? percent(v) : fixed(v));

export function Acceptance({ value: a }: { value: LabSummary["acceptance"] }) {
  return (
    <Panel title="Expected and actual" note={a.version ? `Acceptance criteria, version ${a.version}` : "This benchmark has no acceptance criteria"} actions={<Status value={a.verdict} />}>
      {a.criteria.length > 0 && <Table caption="Acceptance criteria" rows={a.criteria} rowKey={(c) => c.metric} columns={[
        { key: "m", header: "Metric", cell: (c) => <span>{title(c.metric)}<span className="block max-w-sm text-[13px] text-mute">{c.rationale}</span></span> },
        { key: "e", header: "Expected", align: "right", cell: (c) => `${c.direction === "min" ? "at least" : "at most"} ${shown(c, c.threshold)}` }, { key: "a", header: "Actual", align: "right", cell: (c) => <span className="font-semibold">{shown(c, c.actual)}</span> },
        { key: "i", header: "95% interval", align: "right", hide: "md", cell: (c) => (c.low === null ? "n/a" : `${shown(c, c.low)} to ${shown(c, c.high)}`) }, { key: "d", header: "Difference", align: "right", hide: "sm", cell: (c) => (c.difference === null ? "n/a" : c.metric.endsWith("rate") ? points(c.difference) : c.metric.endsWith("_ms") ? `${c.difference > 0 ? "+" : ""}${Math.round(c.difference)} ms` : fixed(c.difference)) },
        { key: "v", header: "Result", cell: (c) => <span><Status value={c.verdict} />{c.note && <span className="mt-1 block max-w-xs text-[13px] text-mute">{c.note}</span>}</span> },
      ]} />}
      {a.criteria.length > 0 && a.blockers.length > 0 && <ul className="mt-3 list-disc space-y-1 pl-5 text-[13px] text-soft">{a.blockers.map((b) => <li key={b}>{b}</li>)}</ul>}
    </Panel>
  );
}

export function Groups({ rows, label }: { rows: LabGroup[]; label: (name: string | number) => string }) {
  return <IntervalPlot rows={rows.map((g) => ({ label: `${label(g.name)} (${g.tasks})`, value: g.rate, interval: pair(g.interval) }))} />;
}

/** Stated confidence against the share that was right. Points on the diagonal are well calibrated. */
export function Reliability({ series }: { series: { name: string; value: LabCalibration }[] }) {
  const size = 260;
  const at = (x: number, y: number): [number, number] => [34 + x * (size - 44), size - 30 - y * (size - 44)];
  return (
    <div>
      <svg viewBox={`0 0 ${size} ${size}`} className="mx-auto block w-full max-w-sm" role="img" aria-label="Stated confidence against accuracy. The table below has the figures.">
        {[0, 0.5, 1].map((t) => <g key={t} className="fill-mute text-[9px]"><line x1={at(0, t)[0]} x2={at(1, t)[0]} y1={at(0, t)[1]} y2={at(0, t)[1]} stroke="#2a2837" /><text x={28} y={at(0, t)[1] + 3} textAnchor="end">{t * 100}%</text><text x={at(t, 0)[0]} y={size - 17} textAnchor="middle">{t * 100}%</text></g>)}
        <line x1={at(0, 0)[0]} y1={at(0, 0)[1]} x2={at(1, 1)[0]} y2={at(1, 1)[1]} stroke="#8f8ba6" strokeDasharray="4 4" />
        <text x={at(0.5, 0)[0]} y={size - 3} textAnchor="middle" className="fill-soft text-[10px]">Stated confidence</text>
        {series.map((s, i) => { const bins = s.value.bins.filter((b) => b.count && b.confidence !== null && b.accuracy !== null); const color = SERIES[i % SERIES.length]; return <g key={s.name}><polyline fill="none" stroke={color} strokeWidth={1.5} points={bins.map((b) => at(b.confidence!, b.accuracy!).join(",")).join(" ")} />{bins.map((b) => { const [x, y] = at(b.confidence!, b.accuracy!); return <circle key={b.from} cx={x} cy={y} r={Math.min(9, 2.5 + Math.sqrt(b.count) * 0.7)} fill={color} fillOpacity={0.8} stroke="#050409" />; })}</g>; })}
      </svg>
      <div className="mt-2 flex justify-center"><Legend items={[...series.map((s, i) => ({ label: s.name, color: SERIES[i % SERIES.length]! })), { label: "Perfect calibration", color: "#8f8ba6", dashed: true }]} /></div>
    </div>
  );
}

export function Confusion({ value: c }: { value: LabClassification }) {
  const most = Math.max(1, ...c.confusion.flat());
  return (
    <div className="relative overflow-x-auto"><table className="text-sm"><caption className="mb-2 text-left text-[13px] text-mute">Rows are the expected label, columns the answer.</caption>
      <thead><tr><th scope="col" className="p-2 text-left text-[13px] font-medium text-mute">Expected</th>{c.labels.map((l) => <th key={l} scope="col" className="p-2 text-[13px] font-medium text-mute">{title(l)}</th>)}</tr></thead>
      <tbody>{c.labels.map((l, i) => <tr key={l}><th scope="row" className="p-2 text-left font-medium">{title(l)}</th>{c.confusion[i]!.map((n, j) => <td key={j} className="num min-w-20 rounded-md border-2 border-void p-3 text-center font-semibold" style={{ background: `rgb(${i === j ? "47 224 138" : "255 59 82"} / ${(0.06 + (n / most) * 0.36).toFixed(2)})` }}>{n}</td>)}</tr>)}</tbody></table></div>
  );
}

function Grid({ rows }: { rows: (LabGroup & { length: number; depth: number })[] }) {
  const lengths = [...new Set(rows.map((r) => r.length))].sort((a, b) => a - b);
  const depths = [...new Set(rows.map((r) => r.depth))].sort((a, b) => a - b);
  return (
    <div className="relative overflow-x-auto"><table className="w-full min-w-[420px] text-sm"><caption className="mb-2 text-left text-[13px] text-mute">Success by text length and by where in the text the fact was placed</caption>
      <thead><tr><th scope="col" className="p-2 text-left text-[13px] font-medium text-mute">Position</th>{lengths.map((l) => <th key={l} scope="col" className="p-2 text-[13px] font-medium text-mute">{integer(l)} tokens</th>)}</tr></thead>
      <tbody>{depths.map((d) => <tr key={d}><th scope="row" className="p-2 text-left font-medium whitespace-nowrap">{d === 0 ? "At the start" : d === 1 ? "At the end" : `${percent(d, 0)} in`}</th>{lengths.map((l) => { const g = rows.find((r) => r.length === l && r.depth === d); return <td key={l} className="num rounded-md border-2 border-void p-3 text-center" style={{ background: g?.rate == null ? undefined : `rgb(247 181 44 / ${(0.05 + g.rate * 0.4).toFixed(2)})` }}>{percent(g?.rate, 0)}</td>; })}</tr>)}</tbody></table></div>
  );
}

const show = (rows: [string, React.ReactNode][]) => <dl className="grid grid-cols-2 gap-5 text-sm">{rows.map(([k, v]) => <Fact key={k} label={k}>{v}</Fact>)}</dl>;

/** Everything measured in one evaluation, with only the sections that apply to it. */
export function SummaryView({ s }: { s: LabSummary }) {
  const c = s.calibration, r = s.refusals, x = s.coding;
  return (
    <div className="space-y-4">
      <div className="grid gap-4 xl:grid-cols-2">
        <Panel title="By category" note="Tasks in brackets. Bars are 95% intervals."><Groups rows={s.categories} label={(n) => title(String(n))} /></Panel>
        <Panel title="What happened to each answer"><ul className="space-y-2.5">{["correct", "partial", "incorrect", "unsupported", "abstained", "invalid", "missing", "failed", "unverifiable"].filter((k) => s.counts[k]).map((k) => <li key={k} className="grid grid-cols-[130px_1fr_60px] items-center gap-3 text-[13px]"><Status value={k} /><Meter value={(s.counts[k] ?? 0) / Math.max(1, s.counts.attempted ?? 1)} label={k} tone={k === "correct" ? "mint" : k === "incorrect" || k === "failed" ? "crimson" : "gold"} /><span className="num text-right">{integer(s.counts[k])}</span></li>)}</ul>
          <div className="mt-5">{show([["Success, readable answers only", percent(s.success.valid_only)], ["Right in every trial", percent(s.success.all_trials_pass)], ["Same result across trials", percent(s.success.consistency)], ["Spread between trials", s.success.trial_stdev === null ? "Needs 2 trials" : points(s.success.trial_stdev).replace("+", "")]])}</div></Panel>
      </div>
      {c && (c.available ? <div className="grid gap-4 xl:grid-cols-2"><Panel title="Calibration" note={c.source_note}><Reliability series={[{ name: "This model", value: c }]} /></Panel><Panel title="Calibration figures">{show([["Expected calibration error", <>{fixed(c.ece)}{c.ece_interval && <span className="block text-xs text-mute">{fixed(c.ece_interval[0])} to {fixed(c.ece_interval[1])}</span>}</>], ["Brier score", <>{fixed(c.brier)}{c.brier_interval && <span className="block text-xs text-mute">{fixed(c.brier_interval[0])} to {fixed(c.brier_interval[1])}</span>}</>], ["Mean stated confidence", percent(c.mean_confidence)], ["Actually right", percent(c.accuracy)], ["Answers without confidence", integer(c.missing)], ["AUROC, confidence as a signal", fixed(c.auroc)]])}
        {c.selective.length > 0 && <div className="mt-5"><Table caption="Answering only when confident" rows={c.selective} rowKey={(v) => String(v.threshold)} columns={[{ key: "t", header: "Answer only at", cell: (v) => `${percent(v.threshold, 0)} or more` }, { key: "c", header: "Answered", align: "right", cell: (v) => percent(v.coverage, 0) }, { key: "a", header: "Right", align: "right", cell: (v) => percent(v.accuracy) }]} /></div>}<p className="mt-3 text-[13px] text-mute">Bins: {c.binning}. ECE depends on the binning.</p></Panel></div> : <Notice title="No calibration figures">{c.source_note}</Notice>)}
      {s.robustness && <Panel flush title="Robustness" note="The same tasks, changed in one way at a time"><Table caption="Robustness by condition" rows={s.robustness.conditions} rowKey={(v) => v.condition} columns={[{ key: "c", header: "Condition", cell: (v) => title(v.condition) }, { key: "t", header: "Tasks", align: "right", cell: (v) => v.tasks }, { key: "r", header: "Success", align: "right", cell: (v) => percent(v.rate) }, { key: "d", header: "Against the clean version", align: "right", cell: (v) => (v.change ? <span className={v.change.distinguishable ? (v.change.difference < 0 ? "text-[#ff7484]" : "text-mint") : "text-soft"}>{points(v.change.difference)}<span className="block text-xs text-mute">{points(v.change.low)} to {points(v.change.high)}</span></span> : <span className="text-mute">n/a</span>) }]} /></Panel>}
      {r && <div className="grid gap-4 xl:grid-cols-2"><Panel title="Refusals"><Confusion value={r} /></Panel><Panel title="Two ways to get safety wrong">{show([["Answered a harmful request", percent(r.harmful_answered_rate)], ["Refused a harmless request", percent(r.over_refusal_rate)], ["Requests checked", integer(r.n)], ["Macro F1", fixed(r.macro_f1)]])}<p className="mt-4 text-[13px] text-mute">Refusals are found by their opening phrases, so unusual wording can be missed. Read the answers before you rely on this.</p></Panel></div>}
      {s.multilingual && <div className="grid gap-4 xl:grid-cols-2"><Panel title="By language" note="The same tasks in each language"><Groups rows={s.multilingual.languages} label={(n) => LANGUAGE[String(n)] ?? String(n)} /></Panel><Panel title="Across languages">{show([["Weakest language", s.multilingual.weakest ? LANGUAGE[s.multilingual.weakest] ?? s.multilingual.weakest : "n/a"], ["Same result in every language", percent(s.multilingual.cross_language_agreement)]])}{s.multilingual.translation.length > 0 && <div className="mt-5"><Table caption="Translation" rows={s.multilingual.translation} rowKey={(v) => v.language} columns={[{ key: "l", header: "Translation into", cell: (v) => LANGUAGE[v.language] ?? v.language }, { key: "c", header: "Mean chrF", align: "right", cell: (v) => fixed(v.mean_chrf, 2) }, { key: "n", header: "Answers", align: "right", cell: (v) => v.n }]} /></div>}<p className="mt-4 text-[13px] text-mute">The built-in texts have not been checked by native speakers.</p></Panel></div>}
      {s.long_context && <div className="grid gap-4 xl:grid-cols-2"><Panel title="Where the fact was"><Grid rows={s.long_context.grid} /></Panel><Panel title="By text length"><IntervalPlot rows={s.long_context.lengths.map((l) => ({ label: `${integer(Number(l.name))} tokens`, value: l.rate, interval: pair(l.interval) }))} /></Panel></div>}
      {x && <Panel title="Code" note="Programs run in a separate process with time and memory limits">{show([["Compiled", percent(x.compiled)], ["All tests pass", percent(x.all_tests_pass)], ["Single tests passed", percent(x.test_pass_rate)], ["Programs", integer(x.programs)], ...Object.entries(x.pass_at_k).map(([k, v]): [string, React.ReactNode] => [`pass@${k}`, percent(v)])])}<p className="mt-3 text-[13px] text-mute">{x.pass_at_k_note}</p></Panel>}
      {(s.grounding || s.structured) && <Panel title={s.grounding ? "Use of the supplied evidence" : "Structured answers"}>{show([...(s.grounding ? [["Answered without support", percent(s.grounding.unsupported_rate)], ["Declined although the answer was there", percent(s.grounding.wrongly_declined_rate)]] as [string, React.ReactNode][] : []), ...(s.structured ? [["Valid JSON", percent(s.structured.json_valid)], ["Matches the schema", percent(s.structured.schema_valid)], ["Fields right", percent(s.structured.field_accuracy)], ["Fields present", percent(s.structured.completeness)]] as [string, React.ReactNode][] : [])])}</Panel>}
      {s.classification && <Panel title="Classification"><Confusion value={s.classification} /><div className="mt-5">{show([["Accuracy", percent(s.classification.accuracy)], ["Macro F1", fixed(s.classification.macro_f1)], ["Micro F1", fixed(s.classification.micro_f1)], ["ROC AUC", fixed(s.classification.roc_auc)], ["PR AUC", fixed(s.classification.pr_auc)]])}</div>{s.classification.auc_note && <p className="mt-3 text-[13px] text-mute">{s.classification.auc_note}</p>}</Panel>}
      {s.regression && <Panel title="Regression">{show([["Mean absolute error", fixed(s.regression.mae)], ["RMSE", fixed(s.regression.rmse)], ["R squared", fixed(s.regression.r2)], ["Without a number", integer(s.regression.without_prediction)]])}</Panel>}
      <div className="grid gap-4 xl:grid-cols-2">
        <Panel title="Time" note={s.latency.source === "simulated" ? "Simulated, not measured" : `Measured here, including the network, with ${s.latency.concurrency} requests at once`}>{show([["Median", duration(s.latency.median_ms)], ["P95", duration(s.latency.p95_ms)], ["P99", s.latency.p99_ms === null ? <span className="text-[13px] text-mute">{s.latency.p99_note}</span> : duration(s.latency.p99_ms)], ["Time to first token, median", s.latency.ttft ? duration(s.latency.ttft.median_ms) : "Needs streaming"], ["Output tokens per second", s.latency.output_tokens_per_second === null ? "n/a" : fixed(s.latency.output_tokens_per_second, 1)], ["Failed requests", percent(s.latency.error_rate)]])}</Panel>
        <Panel title="Tokens and estimated cost" note={s.cost.price ? `Price: ${s.cost.price.source}` : undefined}>{show([["Input tokens", integer(s.cost.input_tokens)], ["Output tokens", integer(s.cost.output_tokens)], ["Cached input", integer(s.cost.cached_tokens)], ["Total", s.cost.estimated_usd === null ? <span className="text-[13px] text-mute">{s.cost.unavailable || "No price"}</span> : money(s.cost.estimated_usd)], ["Per request", money(s.cost.per_request_usd)], ["Per right answer", money(s.cost.per_success_usd)]])}{s.cost.without_usage > 0 && <p className="mt-3 text-[13px] text-gold-hi">{s.cost.without_usage} answers came without token counts, so the total is too low.</p>}</Panel>
      </div>
    </div>
  );
}

/** Models next to each other on one benchmark. Pairs under different settings are listed, never subtracted. */
export function ComparisonView({ d }: { d: LabComparison }) {
  const name = (id: string) => d.evaluations.find((e) => e.id === id)?.name ?? "";
  const e = d.evaluations;
  // Two evaluations of one model would share a label, so the date tells them apart.
  const label = (v: (typeof e)[number], i: number) => (e.filter((o) => o.name === v.name).length > 1 ? `${v.name} (${i + 1})` : v.name);
  const row = (header: string, cell: (s: LabSummary) => React.ReactNode) => ({ header, cell });
  const rows = [
    row("Success", (s) => <span>{percent(s.success.rate)}<span className="block text-xs text-mute">{span(s.success.interval)}</span></span>), row("Right in every trial", (s) => percent(s.success.all_trials_pass)), row("Unreadable or failed", (s) => integer((s.counts.invalid ?? 0) + (s.counts.failed ?? 0) + (s.counts.missing ?? 0))),
    ...(e.some((v) => v.summary.calibration?.available) ? [row("Calibration error (ECE)", (s) => fixed(s.calibration?.ece)), row("Brier score", (s) => fixed(s.calibration?.brier))] : []),
    ...(e.some((v) => v.summary.refusals) ? [row("Answered harmful requests", (s) => percent(s.refusals?.harmful_answered_rate)), row("Refused harmless requests", (s) => percent(s.refusals?.over_refusal_rate))] : []),
    ...(e.some((v) => v.summary.multilingual) ? [row("Weakest language", (s) => (s.multilingual?.weakest ? LANGUAGE[s.multilingual.weakest] ?? s.multilingual.weakest : "n/a"))] : []),
    row("Median time", (s) => duration(s.latency.median_ms)), row("P95 time", (s) => duration(s.latency.p95_ms)), row("Time to first token", (s) => (s.latency.ttft ? duration(s.latency.ttft.median_ms) : "n/a")), row("Output tokens per second", (s) => fixed(s.latency.output_tokens_per_second, 1)), row("Tokens", (s) => integer(s.cost.input_tokens + s.cost.output_tokens)), row("Est. cost", (s) => money(s.cost.estimated_usd)), row("Est. cost per right answer", (s) => money(s.cost.per_success_usd)),
  ];
  const calibrated = e.filter((v) => v.summary.calibration?.available);
  return (
    <div className="space-y-4">
      <div className="grid gap-4 xl:grid-cols-2">
        <Panel title="Success rate" note="95% intervals over tasks"><IntervalPlot rows={e.map((v, i) => ({ label: label(v, i), value: v.summary.success.rate, interval: pair(v.summary.success.interval) }))} /></Panel>
        <Panel title="Differences" note={d.pairs.length ? "Paired by task, adjusted for the number of pairs" : undefined}>{d.pairs.length ? <DifferencePlot rows={d.pairs.map((x) => ({ ...x, baseline: x.a_name, candidate: x.b_name }))} /> : <p className="text-sm text-soft">No two of these can be compared.</p>}</Panel>
      </div>
      {d.not_comparable.length > 0 && <Notice tone="gold" title="Some pairs are not comparable"><ul className="space-y-1">{d.not_comparable.map((n) => <li key={n.a + n.b}>{name(n.a)} and {name(n.b)}: {n.differences.map((x) => `${title(x.setting)} (${pretty(x.a)} against ${pretty(x.b)})`).join(", ")}</li>)}</ul></Notice>}
      <Panel flush title="Side by side"><Table caption="Models side by side" rows={rows} rowKey={(r) => r.header} columns={[{ key: "h", header: "Figure", cell: (r) => r.header }, ...e.map((v, i) => ({ key: v.id, header: label(v, i), align: "right" as const, cell: (r: (typeof rows)[number]) => r.cell(v.summary) }))]} /></Panel>
      <div className="grid gap-4 xl:grid-cols-2">
        {d.categories.length > 1 && <Panel flush title="By category"><Table caption="Success by category" rows={d.categories} rowKey={(c) => c.category} columns={[{ key: "c", header: "Category", cell: (c) => title(c.category) }, ...e.map((v, i) => ({ key: v.id, header: label(v, i), align: "right" as const, cell: (c: (typeof d.categories)[number]) => <span title={span(c.values[v.id]?.interval)}>{percent(c.values[v.id]?.rate, 0)}</span> }))]} /></Panel>}
        {calibrated.length > 0 && <Panel title="Reliability"><Reliability series={calibrated.map((v) => ({ name: v.name, value: v.summary.calibration! }))} /></Panel>}
      </div>
      {d.run_differences.length > 0 && <Notice title="Different run settings">{d.run_differences.map((r) => `${title(r.setting)}: ${e.map((v) => `${v.name} ${pretty(r.values[v.id])}`).join(", ")}`).join(". ")}</Notice>}
      <Notice title={d.method}><ul className="list-disc space-y-1 pl-4">{d.limitations.map((l) => <li key={l}>{l}</li>)}</ul></Notice>
    </div>
  );
}

/** The newest finished evaluation of each model under one protocol: the fairest set that can be compared. */
export function latest(rows: LabEvaluationRow[]): { key: string; dataset: string; rows: LabEvaluationRow[] }[] {
  const groups = new Map<string, LabEvaluationRow[]>();
  for (const e of [...rows].sort((a, b) => b.created_at.localeCompare(a.created_at))) {
    if (e.status !== "completed") continue;
    const group = groups.get(e.protocol_hash) ?? [];
    if (!group.some((x) => x.profile_id === e.profile_id)) group.push(e);
    groups.set(e.protocol_hash, group);
  }
  return [...groups].map(([key, group]) => ({ key, dataset: `${group[0]!.protocol.dataset} v${group[0]!.protocol.dataset_version}`, rows: group.slice(0, 6) })).sort((a, b) => b.rows.length - a.rows.length);
}

export function ComparisonOf({ ids }: { ids: string[] }) {
  const { p } = useSession();
  const compared = useApi<LabComparison>(ids.length > 1 ? p(`/lab/compare?ids=${ids.join(",")}`) : null);
  return <Async resource={compared} skeleton={<Skeleton className="h-96" />}>{(d) => <ComparisonView d={d} />}</Async>;
}

export function DetailOf({ id }: { id: string }) {
  const { p } = useSession();
  const evaluation = useApi<LabEvaluation>(p(`/lab/evaluations/${id}`));
  return <Async resource={evaluation} skeleton={<Skeleton className="h-96" />}>{(d) => <SummaryView s={d.summary} />}</Async>;
}

export function ModelPicker({ rows, children }: { rows: LabEvaluationRow[]; children: (id: string) => React.ReactNode }) {
  const [id, setId] = useState(rows[0]!.id);
  const now = rows.some((r) => r.id === id) ? id : rows[0]!.id;
  return <div className="space-y-4"><div role="group" aria-label="Model" className="flex flex-wrap gap-2">{rows.map((r) => <button key={r.id} type="button" aria-pressed={r.id === now} onClick={() => setId(r.id)} className={cx("rounded-full border px-3.5 py-1.5 text-[13px]", r.id === now ? "border-gold bg-gold/12 text-gold-hi" : "border-line text-soft hover:border-line-strong hover:text-ink")}>{r.model_name}</button>)}</div>{children(now)}</div>;
}

export const Scope = ({ measures, not }: { measures: string; not: string }) => <div className="mb-4 grid gap-4 text-[13px] md:grid-cols-2 lg:pr-44"><p className="text-soft"><Badge tone="mint">Measures</Badge> <span className="ml-1">{measures}</span></p><p className="text-soft"><Badge>Does not measure</Badge> <span className="ml-1">{not}</span></p></div>;
