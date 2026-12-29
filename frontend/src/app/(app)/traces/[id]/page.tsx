"use client";

import { ArrowLeftRight, Bot, Brain, DatabaseZap, Download, Flag, Gauge, ListChecks, LockKeyhole, MessageSquareText, Pin, PinOff, Square, Trash2, Wrench, type LucideIcon } from "lucide-react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useMemo, useState } from "react";
import { PageHeader } from "@/components/shell";
import { Async, Badge, Button, ButtonLink, Checkbox, Code, Confirm, cx, Dialog, Empty, Fact, Field, Input, Nature, Notice, Panel, SearchBox, Select, Status, Tabs, Textarea, useToast } from "@/components/ui";
import { api } from "@/lib/api";
import { clock, dateTime, duration, integer, money, pretty, title } from "@/lib/format";
import { useAction, useApi, useQueryState } from "@/lib/hooks";
import { BUILD, LEAD, useSession } from "@/lib/session";
import { SaveCaseDialog } from "@/components/save-case";
import { layoutSpans, type TraceRow } from "@/lib/trace";
import type { EvaluatorRow, RunDetail, Span } from "@/lib/types";

const KIND: Record<string, { icon: LucideIcon; bar: string; text: string; label: string }> = {
  agent: { icon: Bot, bar: "bg-crimson/80", text: "text-crimson", label: "Agent" },
  model: { icon: Brain, bar: "bg-violet/80", text: "text-violet", label: "Model call" },
  tool: { icon: Wrench, bar: "bg-gold/85", text: "text-gold", label: "Tool call" },
  evaluation: { icon: Gauge, bar: "bg-mint/80", text: "text-mint", label: "Evaluation" },
  retrieval: { icon: ListChecks, bar: "bg-azure/80", text: "text-azure", label: "Retrieval" },
  custom: { icon: MessageSquareText, bar: "bg-slate/80", text: "text-slate", label: "Step" },
};
const look = (kind: string) => KIND[kind] ?? KIND.custom!;
interface Taxon { key: string; name: string; description: string; suggestion: string }

function SpanPanel({ span, run }: { span: Span; run: RunDetail }) {
  const k = look(span.kind);
  const events = run.events.filter((e) => e.span_id === span.span_id);
  const failures = run.failures.filter((f) => f.span_id === span.span_id);
  return (
    <div className="space-y-4">
      <div>
        <p className={cx("flex items-center gap-2 text-[13px]", k.text)}><k.icon className="size-4" aria-hidden />{k.label}</p>
        <h3 className="mt-0.5 text-base font-semibold break-words">{span.name}</h3>
      </div>
      {span.error_message && <Notice tone="crimson" title={title(span.error_type || "error")}>{span.error_message}</Notice>}
      {failures.map((f) => <Notice key={f.id} tone={f.basis === "observed" ? "gold" : "violet"} title={`${title(f.category)} (${f.basis === "observed" ? "observed" : "inferred by rule"})`}>{f.evidence}</Notice>)}
      <dl className="grid grid-cols-2 gap-3.5 text-sm">
        <Fact label="Status"><Status value={span.status} /></Fact><Fact label="Time">{duration(span.duration_ms)}</Fact>
        <Fact label="Started">{clock(span.started_at)}</Fact><Fact label="Attempt">{span.attempt}</Fact>
        {span.model && <Fact label="Model">{span.model}</Fact>}
        {span.kind === "model" && <Fact label="Tokens">{integer(span.input_tokens)} in, {integer(span.output_tokens)} out</Fact>}
      </dl>
      {span.input !== null && <Code title="Input" text={pretty(span.input)} max="16rem" />}
      {span.output !== null && <Code title="Output" text={pretty(span.output)} max="16rem" />}
      {events.length > 0 && (
        <div><h4 className="mb-2 text-[13px] font-medium text-soft">Events</h4>
          <ul className="space-y-2">{events.map((e) => <li key={e.id} className="rounded-md border border-line px-3 py-2 text-[13px]"><span className="flex justify-between gap-3"><span className={e.level === "error" ? "text-[#ff7484]" : e.level === "warning" ? "text-gold-hi" : ""}>{title(e.name.replaceAll(".", " "))}</span><span className="num text-mute">{clock(e.timestamp)}</span></span>{Object.keys(e.attributes).length > 0 && <code className="mt-1 block text-xs break-words text-soft">{JSON.stringify(e.attributes)}</code>}</li>)}</ul></div>
      )}
      {Object.keys(span.attributes).length > 0 && <Code title="Attributes" text={JSON.stringify(span.attributes, null, 2)} max="12rem" />}
    </div>
  );
}

function Timeline({ run }: { run: RunDetail }) {
  const { rows, total } = useMemo(() => layoutSpans(run.spans, run.started_at, run.duration_ms), [run]);
  const [text, setText] = useState("");
  const [kind, setKind] = useState("");
  const [errors, setErrors] = useState(false);
  const [closed, setClosed] = useState<Set<string>>(new Set());
  const firstProblem = run.failures.find((f) => f.is_primary && f.span_id)?.span_id ?? run.spans.find((s) => s.status === "error")?.span_id;
  const [picked, setPicked] = useState<string | null>(null);
  const needle = text.toLowerCase();
  const filtering = Boolean(needle || kind || errors);
  const parents = new Map(run.spans.map((s) => [s.span_id, s.parent_span_id]));
  const hidden = (row: TraceRow) => {
    const seen = new Set<string>();
    for (let up = row.span.parent_span_id; up && !seen.has(up); up = parents.get(up) ?? null) { if (closed.has(up)) return true; seen.add(up); }
    return false;
  };
  const shown = rows.filter((r) => {
    if (filtering) return (!kind || r.span.kind === kind) && (!errors || r.span.status === "error") && (!needle || `${r.span.name} ${pretty(r.span.input)} ${pretty(r.span.output)} ${r.span.error_message}`.toLowerCase().includes(needle));
    return !hidden(r);
  });
  const current = run.spans.find((s) => s.span_id === (picked ?? firstProblem)) ?? run.spans[0];
  if (!run.spans.length) return <Panel><Empty title="No steps recorded yet">{["queued", "running"].includes(run.status) ? "They appear here while the run is working." : "This run ended before its first step."}</Empty></Panel>;
  return (
    <div className="grid items-start gap-4 xl:grid-cols-[minmax(0,1fr)_400px]">
      <Panel flush title="Timeline" note={`${run.spans.length} steps in ${duration(total)}`} actions={<>
        <SearchBox className="w-52" placeholder="Search steps" value={text} onChange={setText} />
        <Select aria-label="Step type" className="!w-auto" value={kind} onChange={(e) => setKind(e.target.value)}><option value="">All types</option>{[...new Set(run.spans.map((s) => s.kind))].map((k) => <option key={k} value={k}>{look(k).label}</option>)}</Select>
        <Checkbox checked={errors} onChange={setErrors}>Errors only</Checkbox>
      </>}>
        <div className="overflow-x-auto border-t border-line pb-2">
          <div className="min-w-[620px]">
            <div aria-hidden className="grid grid-cols-[minmax(220px,38%)_1fr_84px] px-4 py-2 text-xs text-mute"><span>Step</span><span className="num flex justify-between"><span>0</span><span>{duration(total / 2)}</span><span>{duration(total)}</span></span><span className="text-right">Time</span></div>
            <ul aria-label="Steps of the run">
              {shown.map((r) => {
                const k = look(r.span.kind);
                const active = current?.span_id === r.span.span_id;
                return (
                  <li key={r.span.id} className={cx("grid grid-cols-[minmax(220px,38%)_1fr_84px] items-center border-l-2 px-4 text-[13px]", active ? "border-gold bg-gold/8" : "border-transparent hover:bg-white/4")}>
                    <span className="flex min-w-0 items-center gap-1.5 py-1.5" style={{ paddingLeft: filtering ? 0 : r.depth * 16 }}>
                      {!filtering && r.children > 0 ? <button type="button" aria-expanded={!closed.has(r.span.span_id)} aria-label={`Steps inside ${r.span.name}`} onClick={() => setClosed((c) => { const n = new Set(c); if (!n.delete(r.span.span_id)) n.add(r.span.span_id); return n; })} className="num grid size-5 shrink-0 place-items-center rounded-sm border border-line-strong text-xs text-soft hover:text-ink">{closed.has(r.span.span_id) ? "+" : "−"}</button> : <span aria-hidden className="w-5 shrink-0" />}
                      <button type="button" aria-pressed={active} onClick={() => setPicked(r.span.span_id)} className="flex min-w-0 flex-1 items-center gap-2 rounded-sm py-0.5 text-left">
                        <k.icon className={cx("size-4 shrink-0", k.text)} aria-hidden /><span className="truncate">{r.span.name}</span>
                        {r.span.attempt > 1 && <Badge tone="ember">Try {r.span.attempt}</Badge>}
                        {r.span.status === "error" && <span className="shrink-0 text-xs font-medium text-[#ff7484]">Error</span>}
                      </button>
                    </span>
                    <span aria-hidden className="relative h-4 rounded-sm bg-white/3"><span className={cx("absolute inset-y-0.5 rounded-[3px]", r.span.status === "error" ? "bg-[repeating-linear-gradient(135deg,#ff3b52_0_4px,#8f1428_4px_8px)]" : k.bar, r.span.status === "running" && "animate-pulse-dot")} style={{ left: `${r.left * 100}%`, width: `max(3px, ${r.width * 100}%)`, maxWidth: `${(1 - r.left) * 100}%` }} /></span>
                    <span className="num text-right text-soft">{duration(r.span.duration_ms)}</span>
                  </li>
                );
              })}
            </ul>
            {!shown.length && <p className="px-5 py-8 text-center text-sm text-soft">No step matches.</p>}
          </div>
        </div>
      </Panel>
      <section aria-label="Selected step" className="panel p-5 xl:sticky xl:top-5 xl:max-h-[calc(100dvh-2.5rem)] xl:overflow-y-auto">{current && <SpanPanel key={current.span_id} span={current} run={run} />}</section>
    </div>
  );
}

/** The order of recorded calls. Lines move only while the run is working. */
function Flow({ run }: { run: RunDetail }) {
  const steps = run.spans.filter((s) => s.kind !== "agent" && s.kind !== "evaluation");
  const live = run.status === "running";
  const box = "w-40 shrink-0 rounded-lg border bg-[#0b0a13] px-3 py-2.5 text-[13px]";
  const line = <svg aria-hidden width="34" height="12" className="shrink-0 self-center"><path d="M1 6h26" stroke={live ? "#f7b52c" : "#56516b"} strokeWidth="1.6" strokeDasharray="4 4" className={live ? "animate-flow" : ""} /><path d="m25 2 6 4-6 4z" fill={live ? "#f7b52c" : "#8f8ba6"} /></svg>;
  return (
    <Panel title="Flow" note="The calls this run made, in order">
      <ol className="flex flex-wrap items-stretch gap-y-4">
        <li className="flex"><span className={cx(box, "border-azure/60")}><span className="block text-xs text-azure">Task</span><span className="line-clamp-3">{pretty(run.input)}</span></span>{line}</li>
        {steps.map((s) => {
          const k = look(s.kind);
          return <li key={s.id} className="flex"><span className={cx(box, s.status === "error" ? "border-crimson" : "border-line-strong")}><span className={cx("flex items-center gap-1.5 text-xs", k.text)}><k.icon className="size-3.5" aria-hidden />{k.label}{s.attempt > 1 && `, try ${s.attempt}`}</span><span className="block truncate font-medium">{s.name}</span><span className="num text-xs text-mute">{duration(s.duration_ms)}{s.status === "error" && <span className="text-[#ff7484]"> Error</span>}</span></span>{line}</li>;
        })}
        <li className="flex"><span className={cx(box, run.outcome === "fail" ? "border-crimson" : run.status === "completed" ? "border-mint/70" : "border-line-strong")}><span className="block text-xs text-mint">Answer</span><span className="line-clamp-3">{pretty(run.output) || title(run.status)}</span></span></li>
      </ol>
    </Panel>
  );
}

function Evaluations({ run, reload }: { run: RunDetail; reload: () => void }) {
  const { p, can } = useSession();
  const toast = useToast();
  const { busy, run: act } = useAction();
  const evaluators = useApi<EvaluatorRow[]>(p("/evaluators"));
  const [version, setVersion] = useState("");
  const [repeats, setRepeats] = useState("1");
  const [review, setReview] = useState<string | null>(null);
  const evaluate = () => act(async () => { await api.post(p(`/runs/${run.id}/evaluate`), { evaluator_version_id: version, repeats: Number(repeats) || 1 }); toast("Evaluated"); reload(); }, (e) => toast(e, "crimson"));
  const decide = (id: string, decision: "accept" | "reject") => act(async () => { await api.post(p(`/runs/${run.id}/reviews`), { evaluation_id: id, decision }); toast(decision === "accept" ? "You agreed with this score" : "You disagreed with this score"); reload(); }, (e) => toast(e, "crimson"));
  const ended = ["completed", "failed"].includes(run.status);
  return (
    <div className="grid items-start gap-4 xl:grid-cols-[minmax(0,1.4fr)_minmax(0,1fr)]">
      <Panel title="Automated scores" note="Only objective checks decide whether a run passed.">
        {run.evaluations.length ? (
          <ul className="space-y-3">
            {run.evaluations.map((e) => (
              <li key={e.id} className="rounded-lg border border-line p-4">
                <div className="flex flex-wrap items-center gap-2.5"><span className="font-medium">{e.evaluator_name}</span><Nature value={e.nature} />{e.repeat > 0 && <Badge>Repeat {e.repeat + 1}</Badge>}{e.self_judged && <Badge tone="gold">Judged by the same model</Badge>}<span className="ml-auto flex items-center gap-3">{e.score !== null && <span className="num font-semibold">{e.score.toFixed(2)}</span>}<Status value={e.status === "scored" ? (e.passed ? "pass" : "fail") : e.status} /></span></div>
                <p className="mt-2 text-[13px] text-soft">{e.explanation}</p>
                {e.self_judged && <p className="mt-1 text-[13px] text-mute">The model scored its own answer, so this is not independent evidence.</p>}
                {e.evidence !== null && e.evidence !== undefined && <details className="mt-2 text-[13px]"><summary className="rounded-sm text-gold-hi">Evidence</summary><div className="mt-2"><Code text={pretty(e.evidence)} max="12rem" /></div></details>}
                {can(...LEAD, "researcher", "reviewer") && e.status === "scored" && <div className="mt-3 flex gap-2"><Button small variant="ghost" disabled={busy} onClick={() => decide(e.id, "accept")}>Agree</Button><Button small variant="ghost" disabled={busy} onClick={() => decide(e.id, "reject")}>Disagree</Button></div>}
              </li>
            ))}
          </ul>
        ) : <p className="text-sm text-soft">This run has not been evaluated.</p>}
        {ended && can(...BUILD) && (
          <div className="mt-5 flex flex-wrap items-end gap-3 border-t border-line pt-4">
            <Field label="Evaluate with" className="min-w-52 flex-1">{(f) => <Select {...f} value={version} onChange={(e) => setVersion(e.target.value)}><option value="">Choose an evaluator</option>{evaluators.data?.filter((e) => !e.archived).map((e) => <option key={e.id} value={e.version.id}>{e.name} v{e.version.number}</option>)}</Select>}</Field>
            <Field label="Times" className="w-24">{(f) => <Input {...f} type="number" min={1} max={20} value={repeats} onChange={(e) => setRepeats(e.target.value)} />}</Field>
            <Button busy={busy} disabled={!version} onClick={evaluate}>Evaluate</Button>
          </div>
        )}
      </Panel>
      <Panel title="Human reviews" actions={can(...LEAD, "researcher", "reviewer") && ended && <Button small onClick={() => setReview("")}>Add review</Button>}>
        {run.reviews.length ? <ul className="space-y-3">{run.reviews.map((r) => <li key={r.id} className="border-b border-line/70 pb-3 last:border-0"><p className="flex flex-wrap items-center gap-2 text-sm"><span className="font-medium">{r.reviewer}</span>{r.passed !== null && <Status value={r.passed ? "pass" : "fail"} />}{r.decision !== "none" && <Badge tone={r.decision === "accept" ? "mint" : "crimson"}>{r.decision === "accept" ? "Agreed with a score" : "Disagreed with a score"}</Badge>}<span className="ml-auto text-xs text-mute">{dateTime(r.created_at)}</span></p>{r.comment && <p className="mt-1 text-[13px] text-soft">{r.comment}</p>}{r.error_labels.length > 0 && <p className="mt-1.5 flex flex-wrap gap-1.5">{r.error_labels.map((l) => <Badge key={l}>{title(l)}</Badge>)}</p>}</li>)}</ul> : <p className="text-sm text-soft">Nobody has reviewed this run.</p>}
      </Panel>
      {review !== null && <ReviewDialog run={run} onClose={() => setReview(null)} onSaved={() => { setReview(null); reload(); }} />}
    </div>
  );
}

function ReviewDialog({ run, onClose, onSaved }: { run: RunDetail; onClose: () => void; onSaved: () => void }) {
  const { p } = useSession();
  const { busy, run: act } = useAction();
  const taxonomy = useApi<Taxon[]>(p("/taxonomy"));
  const [passed, setPassed] = useState<boolean | null>(null);
  const [comment, setComment] = useState("");
  const [labels, setLabels] = useState<string[]>([]);
  const [error, setError] = useState<string | null>(null);
  const save = () => act(async () => { await api.post(p(`/runs/${run.id}/reviews`), { passed, comment, error_labels: labels }); onSaved(); }, setError);
  return (
    <Dialog open onClose={onClose} title={`Review run #${run.number}`} footer={<><Button onClick={onClose}>Cancel</Button><Button variant="primary" busy={busy} disabled={passed === null && !comment} onClick={save}>Save review</Button></>}>
      <div className="space-y-5">
        <fieldset><legend className="mb-2 text-[13px] font-medium text-soft">Did the agent do the task?</legend><div className="flex gap-2">{([[true, "Yes"], [false, "No"]] as const).map(([v, l]) => <Button key={l} aria-pressed={passed === v} className={passed === v ? "!border-gold !bg-gold/15" : ""} onClick={() => setPassed(v)}>{l}</Button>)}</div></fieldset>
        {passed === false && <fieldset><legend className="mb-2 text-[13px] font-medium text-soft">What went wrong?</legend><div className="grid gap-2 sm:grid-cols-2">{taxonomy.data?.map((t) => <Checkbox key={t.key} checked={labels.includes(t.key)} onChange={(v) => setLabels(v ? [...labels, t.key] : labels.filter((x) => x !== t.key))}>{t.name}</Checkbox>)}</div></fieldset>}
        <Field label="Comment" required={false}>{(f) => <Textarea {...f} value={comment} onChange={(e) => setComment(e.target.value)} />}</Field>
        {error && <Notice tone="crimson">{error}</Notice>}
      </div>
    </Dialog>
  );
}

export default function TracePage() {
  const { id } = useParams<{ id: string }>();
  const { p, can } = useSession();
  const router = useRouter();
  const toast = useToast();
  const { busy, run: act } = useAction();
  const [f, set] = useQueryState({ tab: "timeline" });
  const [removing, setRemoving] = useState(false);
  const [saving, setSaving] = useState(false);
  const run = useApi<RunDetail>(p(`/runs/${id}`), (r) => (["queued", "running", "awaiting_approval"].includes(r.status) ? 1500 : false));
  const taxonomy = useApi<Taxon[]>(p("/taxonomy"));
  const r = run.data;
  const live = r && ["queued", "running", "awaiting_approval"].includes(r.status);
  const call = (path: string, text: string) => act(async () => { await api.post(p(`/runs/${id}${path}`)); toast(text); await run.reload(); }, (e) => toast(e, "crimson"));
  const save = () => { const url = URL.createObjectURL(new Blob([JSON.stringify(r, null, 2)], { type: "application/json" })); const a = document.createElement("a"); a.href = url; a.download = `run-${r?.number}.json`; a.click(); URL.revokeObjectURL(url); };
  return (
    <>
      <PageHeader back={{ href: "/traces", label: "Traces" }} title={<>Run #{r?.number ?? "…"}{r && <Status value={r.status} />}{r && r.outcome !== "unscored" && <Status value={r.outcome} />}</>}
        subtitle={r && <><Link href={`/agents/${r.agent_id}`} className="text-gold-hi underline underline-offset-4">{r.agent_name}</Link>{r.agent_version && `, version ${r.agent_version}`}, {dateTime(r.started_at)}{r.benchmark_id && <>, from <Link href={`/benchmarks/${r.benchmark_id}`} className="text-gold-hi underline-offset-4 hover:underline">{r.benchmark_name}</Link></>}</>}
        actions={r && <>
          {live && can(...BUILD) && <Button icon={Square} busy={busy} onClick={() => call("/cancel", "Cancelled")}>Cancel run</Button>}
          {can(...BUILD) && <Button variant="ghost" icon={r.pinned ? PinOff : Pin} busy={busy} onClick={() => call("/pin", r.pinned ? "Unpinned" : "Pinned: kept past the retention period")}>{r.pinned ? "Unpin" : "Pin"}</Button>}
          {!live && <ButtonLink variant="ghost" icon={ArrowLeftRight} href={`/traces/compare?a=${id}`}>Compare</ButtonLink>}
          {!live && can(...BUILD) && <Button variant="ghost" icon={DatabaseZap} onClick={() => setSaving(true)}>Save as test case</Button>}
          <Button variant="ghost" icon={Download} onClick={save}>JSON</Button>
          {!live && can(...LEAD) && <Button variant="ghost" icon={Trash2} onClick={() => setRemoving(true)}>Delete</Button>}
        </>} />
      <Async resource={run}>
        {(data) => {
          const primary = data.failures.find((x) => x.is_primary);
          const taxon = taxonomy.data?.find((t) => t.key === primary?.category);
          const waiting = data.approvals.find((a) => a.status === "pending");
          return (
            <div className="space-y-4">
              {waiting && <Notice tone="violet" title={`Waiting for approval: ${waiting.action}`} action={<ButtonLink small icon={LockKeyhole} href={`/approvals?open=${waiting.id}`}>Review it</ButtonLink>}>{waiting.reason}</Notice>}
              {primary && <Notice tone={primary.basis === "observed" ? "crimson" : "violet"} title={`${taxon?.name ?? title(primary.category)} (${primary.basis === "observed" ? "observed in the trace" : "inferred by a rule"})`}>{primary.evidence} {taxon && <span className="mt-1 block">Next step: {taxon.suggestion}</span>}</Notice>}
              {data.error_message && !primary && <Notice tone="crimson" title={title(data.error_type || "error")}>{data.error_message}</Notice>}
              <dl className="panel grid grid-cols-2 gap-x-6 gap-y-4 p-5 text-sm sm:grid-cols-4 xl:grid-cols-8">
                <Fact label="Total time">{duration(data.duration_ms)}</Fact><Fact label="Model">{data.model || "n/a"}</Fact><Fact label="Model calls">{data.model_calls}</Fact><Fact label="Tool calls">{data.tool_calls}{data.tool_errors > 0 && <span className="text-[#ff7484]"> ({data.tool_errors} failed)</span>}</Fact>
                <Fact label="Retries">{data.retries}</Fact><Fact label="Tokens">{data.input_tokens === null ? "Not reported" : `${integer(data.input_tokens)} in, ${integer(data.output_tokens)} out`}{!data.usage_complete && data.input_tokens !== null && <span className="block text-xs text-mute">Some calls did not report usage</span>}</Fact><Fact label="Estimated cost">{money(data.cost_usd)}</Fact><Fact label="Seed">{data.seed ?? "n/a"}</Fact>
              </dl>
              <Tabs label="Run sections" value={f.tab} onChange={(tab) => set({ tab })} items={[{ id: "timeline", label: "Timeline" }, { id: "flow", label: "Flow" }, { id: "io", label: "Input and output" }, { id: "evaluations", label: "Evaluations", count: data.evaluations.length }, { id: "details", label: "Details" }]} />
              {f.tab === "timeline" && <Timeline run={data} />}
              {f.tab === "flow" && <Flow run={data} />}
              {f.tab === "io" && <div className="grid gap-4 xl:grid-cols-2"><Code title="Task" text={pretty(data.input)} /><Code title="Answer" text={pretty(data.output) || "(none)"} />{data.case && data.case.expected !== null && <Code title="Expected answer" text={pretty(data.case.expected)} />}{data.meta.expected !== undefined && <Code title="Expected answer" text={pretty(data.meta.expected)} />}{data.case && Object.keys(data.case.criteria).length > 0 && <Code title="Test criteria" text={pretty(data.case.criteria)} />}</div>}
              {f.tab === "evaluations" && <Evaluations run={data} reload={() => void run.reload()} />}
              {f.tab === "details" && (
                <div className="grid items-start gap-4 xl:grid-cols-2">
                  <Panel title="All failure signals" note="Rules look at the trace. Each one names its evidence.">
                    {data.failures.length ? <ul className="space-y-3">{data.failures.map((x) => <li key={x.id} className="text-sm"><p className="flex flex-wrap items-center gap-2"><Flag className="size-4 text-crimson" aria-hidden />{title(x.category)}{x.is_primary && <Badge tone="crimson">Main cause</Badge>}{x.recovered && <Badge tone="mint">Recovered</Badge>}<Badge tone={x.basis === "observed" ? "azure" : "violet"}>{x.basis === "observed" ? "Observed" : "Inferred by rule"}</Badge></p><p className="mt-1 text-[13px] text-soft">{x.evidence}</p></li>)}</ul> : <p className="text-sm text-soft">None.</p>}
                    {data.meta.injected_fault && <div className="mt-4"><Notice tone="violet" title="Synthetic fault">The simulator introduced &ldquo;{title(data.meta.injected_fault)}&rdquo; on purpose. This is the known truth, used to check the rules above.</Notice></div>}
                  </Panel>
                  <Code title="Configuration used" text={JSON.stringify(data.config, null, 2) ?? "Not recorded"} />
                  <Code title="Metadata" text={JSON.stringify(data.meta, null, 2)} />
                </div>
              )}
              <p className="text-[13px] text-mute">These are recorded calls, inputs and outputs. A model&rsquo;s private reasoning is not collected, and nothing here claims to show it.</p>
            </div>
          );
        }}
      </Async>
      {saving && r && <SaveCaseDialog run={r} onClose={() => setSaving(false)} />}
      <Confirm open={removing} onClose={() => setRemoving(false)} title="Delete this run?" action="Delete run" onConfirm={async () => { await api.delete(p(`/runs/${id}`)); toast("Run deleted"); router.push("/traces"); }}><p>Its trace, scores and reviews are removed too. This cannot be undone.</p></Confirm>
    </>
  );
}
