"use client";

import { ArrowLeftRight } from "lucide-react";
import Link from "next/link";
import { useState, type ReactNode } from "react";
import { PageHeader } from "@/components/shell";
import { Async, Badge, Button, Checkbox, Code, cx, Empty, Notice, Panel, Select, Status, Table, type Tone } from "@/components/ui";
import { query } from "@/lib/api";
import { duration, integer, money, pretty, title } from "@/lib/format";
import { useApi, useQueryState } from "@/lib/hooks";
import { useSession } from "@/lib/session";
import type { AlignedStep, RunComparison, RunRow, RunSide } from "@/lib/types";

const STATE: Record<string, { tone: Tone; label: string }> = {
  same: { tone: "slate", label: "Same" }, different: { tone: "gold", label: "Different" }, only_a: { tone: "azure", label: "Only in A" }, only_b: { tone: "violet", label: "Only in B" },
};
const WORD: Record<string, string> = { input: "input", output: "output", status: "status", error_type: "error" };

function Picker({ label, value, onChange, not, run }: { label: string; value: string; onChange: (id: string) => void; not: string; run?: RunSide }) {
  const { p } = useSession();
  const recent = useApi<{ items: RunRow[] }>(p("/runs" + query({ limit: 100 })));
  const known = recent.data?.items.some((r) => r.id === value);
  return (
    <Select aria-label={label} value={value} onChange={(e) => onChange(e.target.value)}>
      <option value="">{label}</option>
      {value && !known && <option value={value}>{run?.id === value ? `#${run.number} ${run.agent_name}: ${String(run.input ?? "").slice(0, 60)}` : "Chosen run"}</option>}
      {recent.data?.items.filter((r) => r.id !== not).map((r) => <option key={r.id} value={r.id}>#{r.number} {r.agent_name}: {(r.preview ?? "").slice(0, 60)}</option>)}
    </Select>
  );
}

function Step({ step, side }: { step: AlignedStep | null; side: string }) {
  if (!step) return <div className="rounded-md border border-dashed border-line p-4 text-[13px] text-mute">Run {side} has no such step.</div>;
  return (
    <div className="min-w-0 space-y-3">
      <p className="flex flex-wrap items-center gap-2 text-[13px] text-soft"><span className="font-semibold text-ink">Run {side}</span><Status value={step.status} />{duration(step.duration_ms)}</p>
      {step.error_message && <Notice tone="crimson">{step.error_message}</Notice>}
      {step.kind !== "model" && <Code title="Input" text={pretty(step.input)} max="12rem" />}
      <Code title="Output" text={pretty(step.output)} max="12rem" />
    </div>
  );
}

const ROWS: { label: string; get: (r: RunSide) => ReactNode; raw: (r: RunSide) => unknown }[] = [
  { label: "Result", get: (r) => <Status value={r.outcome === "unscored" ? r.status : r.outcome} />, raw: (r) => r.outcome + r.status },
  { label: "Failure", get: (r) => (r.primary_failure ? title(r.primary_failure) : "None"), raw: (r) => r.primary_failure },
  { label: "Model", get: (r) => r.model || "n/a", raw: (r) => r.model },
  { label: "Time", get: (r) => duration(r.duration_ms), raw: (r) => r.duration_ms },
  { label: "Model calls", get: (r) => r.model_calls, raw: (r) => r.model_calls },
  { label: "Tool calls", get: (r) => `${r.tool_calls}${r.tool_errors ? `, ${r.tool_errors} failed` : ""}`, raw: (r) => `${r.tool_calls}/${r.tool_errors}` },
  { label: "Retries", get: (r) => r.retries, raw: (r) => r.retries },
  { label: "Tokens", get: (r) => (r.input_tokens === null ? "Not reported" : integer(r.input_tokens + (r.output_tokens ?? 0))), raw: (r) => (r.input_tokens ?? 0) + (r.output_tokens ?? 0) },
  { label: "Estimated cost", get: (r) => money(r.cost_usd), raw: (r) => r.cost_usd },
];

function View({ d }: { d: RunComparison }) {
  const [open, setOpen] = useState<number | null>(d.first_difference);
  const [all, setAll] = useState(d.counts.same < 12);
  const shown = d.steps.map((s, i) => ({ ...s, i })).filter((s) => all || s.state !== "same");
  const head = (r: RunSide, side: string) => <Link href={`/traces/${r.id}`} className="text-gold-hi underline underline-offset-4">Run {side}: #{r.number} {r.agent_name}</Link>;
  const current = open === null ? null : d.steps[open];
  return (
    <div className="space-y-4">
      {!d.same_task && <Notice tone="gold" title="These runs had different tasks">Differences between them are expected.</Notice>}
      <Notice tone={d.first_difference === null ? "mint" : "azure"} title={d.first_difference === null ? "Every step is the same" : `They part at step ${d.first_difference + 1} of ${d.steps.length}`}>
        {d.counts.same} the same, {d.counts.different} different, {d.counts.only_a} only in A, {d.counts.only_b} only in B. The final answers are {d.same_answer ? "identical" : "different"}.
      </Notice>
      <div className="grid items-start gap-4 xl:grid-cols-2">
        <Panel flush title="At a glance"><Table caption="Both runs at a glance" rows={ROWS} rowKey={(r) => r.label} columns={[{ key: "l", header: "", cell: (r) => <span className="text-soft">{r.label}</span> }, { key: "a", header: `A: #${d.a.number}`, cell: (r) => r.get(d.a) }, { key: "b", header: `B: #${d.b.number}`, cell: (r) => <span className={cx(r.raw(d.a) !== r.raw(d.b) && "font-semibold text-gold-hi")}>{r.get(d.b)}</span> }]} /></Panel>
        <div className="space-y-4"><Code title="Answer of run A" text={pretty(d.a.output) || "(none)"} max="10rem" /><Code title="Answer of run B" text={pretty(d.b.output) || "(none)"} max="10rem" /><p className="flex flex-wrap gap-x-6 gap-y-1 text-sm">{head(d.a, "A")}{head(d.b, "B")}</p></div>
      </div>
      <Panel flush title="Step by step" note="Steps that do the same job are paired, in order" actions={d.counts.same > 0 && <Checkbox checked={all} onChange={setAll}>Show equal steps</Checkbox>}>
        <ol className="border-t border-line">
          {shown.map((s) => {
            const step = (s.a ?? s.b)!;
            const name = s.a && s.b && s.a.name !== s.b.name ? `${s.a.name} and ${s.b.name}` : step.name;
            return (
              <li key={s.i} className="border-b border-line/70 last:border-0">
                <button type="button" aria-expanded={open === s.i} onClick={() => setOpen(open === s.i ? null : s.i)} className={cx("flex w-full flex-wrap items-center gap-3 px-5 py-2.5 text-left text-sm hover:bg-white/4", open === s.i && "bg-gold/8")}>
                  <span className="num w-6 text-mute">{s.i + 1}</span><span className="min-w-0 flex-1 truncate font-medium">{name}<span className="font-normal text-mute"> {step.kind}</span></span>
                  {s.changes.length > 0 && <span className="text-[13px] text-soft">{s.changes.map((c) => WORD[c] ?? c).join(", ")} changed</span>}
                  <Badge tone={STATE[s.state]!.tone}>{STATE[s.state]!.label}</Badge>
                </button>
                {open === s.i && current && <div className="grid gap-4 border-t border-line/70 bg-void/50 p-5 lg:grid-cols-2"><Step step={current.a} side="A" /><Step step={current.b} side="B" /></div>}
              </li>
            );
          })}
        </ol>
        {!shown.length && <p className="px-5 py-8 text-center text-sm text-soft">{d.steps.length ? "All steps are equal." : "Neither run has recorded steps."}</p>}
      </Panel>
    </div>
  );
}

export default function CompareRunsPage() {
  const { p } = useSession();
  const [f, set] = useQueryState({ a: "", b: "" });
  const ready = f.a && f.b && f.a !== f.b;
  const result = useApi<RunComparison>(ready ? p("/compare-runs" + query({ a: f.a, b: f.b })) : null);
  return (
    <>
      <PageHeader back={{ href: "/traces", label: "Traces" }} title="Compare two runs" subtitle="See where they part, and what came of it" />
      <div className="mb-4 grid items-center gap-2 md:grid-cols-[1fr_auto_1fr]">
        <Picker label="Run A" value={f.a} not={f.b} run={result.data?.a} onChange={(a) => set({ a })} />
        <Button variant="ghost" icon={ArrowLeftRight} disabled={!f.a && !f.b} onClick={() => set({ a: f.b, b: f.a })}>Swap</Button>
        <Picker label="Run B" value={f.b} not={f.a} run={result.data?.b} onChange={(b) => set({ b })} />
      </div>
      {ready ? <Async resource={result}>{(d) => <View key={d.a.id + d.b.id} d={d} />}</Async> : <div className="panel"><Empty icon={ArrowLeftRight} title="Choose two runs">A run that passed and one that failed on the same task show the most.</Empty></div>}
    </>
  );
}
