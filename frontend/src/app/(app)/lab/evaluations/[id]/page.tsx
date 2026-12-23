"use client";

import { Ban, Download, FlaskConical, Play, Trash2 } from "lucide-react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useState } from "react";
import { NumberField } from "@/components/inputs";
import { Acceptance, span, SummaryView } from "@/components/lab-parts";
import { PageHeader } from "@/components/shell";
import { Async, Badge, Button, ButtonLink, Code, Confirm, cx, Dialog, Empty, Fact, Field, Meter, Notice, Pager, Panel, Select, Status, SyntheticBadge, Table, Tabs, useToast } from "@/components/ui";
import { api, download, query } from "@/lib/api";
import { dateTime, duration, integer, money, percent, pretty, title } from "@/lib/format";
import { useAction, useApi, useQueryState } from "@/lib/hooks";
import { BUILD, LEAD, useSession } from "@/lib/session";
import type { Json, LabEvaluation } from "@/lib/types";

interface Answer {
  id: string; case_key: string; trial: number; status: string; verdict: string; score: number | null; output: string; parsed: unknown; detail: Json; confidence: number | null; latency_ms: number | null; ttft_ms: number | null;
  input_tokens: number | null; output_tokens: number | null; cost_usd: number | null; attempts: number; response_model: string; error: string; category: string; input: string; expected: unknown; image: string | null; scoring: Json;
}
const ACTIVE = ["queued", "running"];
const LIMIT = 20;

function Answers({ e, verdict, category, change }: { e: LabEvaluation; verdict: string; category: string; change: (n: { verdict?: string; category?: string }) => void }) {
  const { p } = useSession();
  const [offset, setOffset] = useState(0);
  const [open, setOpen] = useState<Answer | null>(null);
  const list = useApi<{ total: number; items: Answer[] }>(p(`/lab/evaluations/${e.id}/responses${query({ verdict, category, limit: LIMIT, offset })}`));
  const move = (n: { verdict?: string; category?: string }) => { setOffset(0); change(n); };
  return (
    <>
      <div className="grid gap-4 sm:grid-cols-2 lg:max-w-2xl"><Field label="Show">{(x) => <Select {...x} value={verdict} onChange={(v) => move({ verdict: v.target.value })}><option value="">All answers</option><option value="problems">Everything that was not correct</option>{["correct", "partial", "incorrect", "unsupported", "abstained", "invalid", "missing", "failed", "unverifiable"].filter((k) => e.summary.counts?.[k]).map((k) => <option key={k} value={k}>{title(k)} ({e.summary.counts[k]})</option>)}</Select>}</Field><Field label="Category">{(x) => <Select {...x} value={category} onChange={(v) => move({ category: v.target.value })}><option value="">All</option>{e.summary.categories?.map((c) => <option key={c.name} value={String(c.name)}>{title(String(c.name))}</option>)}</Select>}</Field></div>
      <Async resource={list}>{(d) => <Panel flush><Table caption="Answers" rows={d.items} rowKey={(a) => a.id} onSelect={setOpen} empty={<Empty title="No answers here" />} columns={[
        { key: "c", header: "Case", cell: (a) => <span><code className="text-[13px] whitespace-nowrap">{a.case_key}</code><span className="block text-xs text-mute">trial {a.trial + 1}</span></span> }, { key: "q", header: "Question", hide: "sm", cell: (a) => <span className="line-clamp-2 max-w-sm text-soft">{a.input}</span> },
        { key: "e", header: "Expected", hide: "md", cell: (a) => <span className="line-clamp-2 max-w-40">{pretty(a.expected)}</span> }, { key: "a", header: "Answer", cell: (a) => <span className="line-clamp-2 max-w-sm break-words">{a.output || a.error || <span className="text-mute">Empty</span>}</span> }, { key: "v", header: "Result", cell: (a) => <Status value={a.verdict} /> },
      ]} /><Pager total={d.total} limit={LIMIT} offset={offset} onChange={setOffset} /></Panel>}</Async>
      <Dialog open={!!open} side onClose={() => setOpen(null)} title={open ? `${open.case_key}, trial ${open.trial + 1}` : ""}>{open && <div className="space-y-4">
        <div className="flex flex-wrap items-center gap-2"><Status value={open.verdict} /><Badge>{title(open.category)}</Badge>{open.confidence !== null && <Badge tone="azure">{percent(open.confidence, 0)} sure</Badge>}{open.attempts > 1 && <Badge>{open.attempts} attempts</Badge>}</div>
        {typeof open.detail?.why === "string" && <p className="text-sm">{open.detail.why}</p>}{open.error && <Notice tone="crimson">{open.error}</Notice>}
        <Code title="Question" text={open.input} max="14rem" />
        {/* eslint-disable-next-line @next/next/no-img-element -- a data URL has nothing to optimise */}
        {open.image && <img src={open.image} alt={`Picture sent with ${open.case_key}`} className="max-h-60 rounded-md border border-line" />}
        <div className="grid gap-3 sm:grid-cols-2"><Code title="Reference" text={pretty(open.expected) || "None"} max="8rem" /><Code title="Read from the answer" text={pretty(open.parsed) || "Nothing"} max="8rem" /></div><Code title="Full answer" text={open.output || "Empty"} max="20rem" />
        <details><summary className="text-sm text-gold-hi">How it was scored</summary><div className="mt-2 space-y-3"><Code title="Rule" text={JSON.stringify(open.scoring, null, 2)} max="12rem" /><Code title="Details" text={JSON.stringify(open.detail, null, 2)} max="16rem" /></div></details>
        <dl className="grid grid-cols-2 gap-4 text-sm"><Fact label="Time">{duration(open.latency_ms)}</Fact><Fact label="Time to first token">{duration(open.ttft_ms)}</Fact><Fact label="Tokens">{integer(open.input_tokens)} in, {integer(open.output_tokens)} out</Fact><Fact label="Est. cost">{money(open.cost_usd)}</Fact><Fact label="Model that answered">{open.response_model || "Not reported"}</Fact></dl>
      </div>}</Dialog>
    </>
  );
}

function Errors({ e, open }: { e: LabEvaluation; open: (n: { verdict?: string; category?: string; tab: string }) => void }) {
  const rows = [...e.summary.categories].filter((c) => (c.rate ?? 1) < 1).sort((a, b) => (a.rate ?? 1) - (b.rate ?? 1));
  if (!rows.length) return <div className="panel p-6 text-sm text-soft">Every scored answer was right. The benchmark may be too easy to say more.</div>;
  return <Panel flush title="Weakest first" note="Open a category to read the answers. Counts show where to look, not why it happened."><Table caption="Categories by errors" rows={rows} rowKey={(c) => String(c.name)} columns={[{ key: "n", header: "Category", cell: (c) => <span className="font-medium">{title(String(c.name))}</span> }, { key: "w", header: "Not right", align: "right", cell: (c) => `${Math.round(c.n * (1 - (c.rate ?? 0)))} of ${c.n}` }, { key: "r", header: "Success", align: "right", cell: (c) => <span>{percent(c.rate)}<span className="block text-xs text-mute">{span(c.interval)}</span></span> }, { key: "o", header: "Open", cell: (c) => <Button small variant="ghost" onClick={() => open({ tab: "answers", verdict: "problems", category: String(c.name) })}>Read them</Button> }]} /></Panel>;
}

export default function EvaluationPage() {
  const { id } = useParams<{ id: string }>();
  const { p, project, can, role } = useSession();
  const router = useRouter();
  const toast = useToast();
  const { busy, run } = useAction();
  const [f, set] = useQueryState({ tab: "results", verdict: "", category: "" });
  const [dialog, setDialog] = useState<"resume" | "delete" | null>(null);
  const [cost, setCost] = useState<number | null>(null);
  const [tokens, setTokens] = useState<number | null>(null);
  const evaluation = useApi<LabEvaluation>(p(`/lab/evaluations/${id}`), (d) => (ACTIVE.includes(d.status) ? 1500 : false));
  const e = evaluation.data;
  const act = (work: () => Promise<unknown>, text: string) => run(async () => { await work(); setDialog(null); toast(text); await evaluation.reload(); }, (x) => toast(x, "crimson"));
  const get = (format: string, end: string) => void download(p(`/lab/evaluations/${id}/export?format=${format}`), `evaluation-${id.slice(0, 8)}.${end}`).catch((x: Error) => toast(x.message, "crimson"));
  const early = e && ["stopped", "interrupted", "failed", "cancelled"].includes(e.status);
  return (
    <>
      <PageHeader back={{ href: "/lab/history", label: "Evaluation history" }} title={<>{e ? e.model_name : "Evaluation"}{e && <Status value={e.status} />}{!project.is_demo && e?.synthetic && <SyntheticBadge />}</>} subtitle={e && <>{e.protocol.dataset} v{e.protocol.dataset_version}, {title(e.capability).toLowerCase()}</>}
        actions={e && <>{role !== "viewer" && e.done > 0 && <><Button variant="ghost" icon={Download} onClick={() => get("markdown", "md")}>Report</Button><Button variant="ghost" icon={Download} onClick={() => get("json", "json")}>JSON</Button><Button variant="ghost" icon={Download} onClick={() => get("csv", "csv")}>CSV</Button></>}{can(...BUILD) && ACTIVE.includes(e.status) && <Button icon={Ban} busy={busy} onClick={() => act(() => api.post(p(`/lab/evaluations/${id}/cancel`)), "Stopping")}>Cancel</Button>}{can(...BUILD) && early && <Button variant="primary" icon={Play} onClick={() => setDialog("resume")}>Resume</Button>}{e.status === "completed" && <ButtonLink icon={FlaskConical} href={`/lab/compare?ids=${id}`}>Compare</ButtonLink>}</>} />
      <Async resource={evaluation}>
        {(d) => (
          <div className="space-y-4">
            {ACTIVE.includes(d.status) && <Panel><div className="flex items-center justify-between text-sm"><span role="status">{d.status === "queued" ? "Waiting for a free place" : `${integer(d.done)} of ${integer(d.total)} answers`}</span><span className="num text-mute">{money(d.cost_usd)}</span></div><div className="mt-3"><Meter value={d.total ? d.done / d.total : 0} label="Progress" /></div></Panel>}
            {d.error && <Notice tone={d.status === "stopped" ? "gold" : "crimson"} title={d.status === "stopped" ? "It stopped before passing a limit" : "It did not finish"}>{d.error} {d.done > 0 && `The ${d.done} answers so far are kept.`}</Notice>}
            {d.status !== "completed" && !ACTIVE.includes(d.status) && d.done > 0 && <Notice tone="gold">These figures cover only {d.done} of {d.total} answers. They are not a result for the whole benchmark.</Notice>}
            {d.summary?.success && <dl className="panel grid grid-cols-2 divide-line md:grid-cols-5 md:divide-x">{([["Success", percent(d.summary.success.rate), span(d.summary.success.interval)], ["Tasks", integer(d.summary.counts.tasks), `${d.trials} ${d.trials === 1 ? "trial" : "trials"} each`], ["Median time", duration(d.summary.latency.median_ms), `P95 ${duration(d.summary.latency.p95_ms)}`], ["Est. cost", money(d.summary.cost.estimated_usd), `${integer(d.input_tokens + d.output_tokens)} tokens`], ["Threshold", <Status key="v" value={d.summary.acceptance.verdict} />, ""]] as const).map(([k, v, s]) => <div key={k} className="px-5 py-4"><dt className="text-[13px] text-soft">{k}</dt><dd className={cx("num mt-1 font-semibold", k !== "Threshold" && "text-2xl")}>{v}<span className="block text-xs font-normal text-mute">{s}</span></dd></div>)}</dl>}
            <Tabs label="Evaluation sections" value={f.tab} onChange={(tab) => set({ tab })} items={[{ id: "results", label: "Results" }, { id: "errors", label: "Errors" }, { id: "answers", label: "Answers", count: d.done }, { id: "settings", label: "Settings" }]} />
            {!d.summary?.success && f.tab !== "settings" ? <div className="panel"><Empty title="No answers yet" /></div> : <>
              {f.tab === "results" && <><Acceptance value={d.summary.acceptance} /><SummaryView s={d.summary} /></>}
              {f.tab === "errors" && <Errors e={d} open={(n) => set(n)} />}
              {f.tab === "answers" && <Answers e={d} verdict={f.verdict} category={f.category} change={(n) => set(n)} />}
            </>}
            {f.tab === "settings" && <div className="grid items-start gap-4 xl:grid-cols-2">
              <Panel title="Model"><dl className="grid grid-cols-2 gap-5 text-sm"><Fact label="Requested"><code>{d.model_snapshot.provider} / {d.model_snapshot.model}</code></Fact><Fact label="Version label">{d.model_snapshot.version_label || "Not given"}</Fact><Fact label="Reported with the answers">{Object.entries(d.summary?.observed_models ?? {}).map(([k, v]) => `${k} (${v})`).join(", ") || "Nothing"}</Fact><Fact label="AgentOps version">{d.model_snapshot.software_version}</Fact><Fact label="Registry"><Link href={`/lab/models/${d.profile_id}`} className="text-gold-hi hover:underline">{d.model_name}</Link></Fact></dl></Panel>
              <Panel title="Protocol" note={`Identity ${d.protocol_hash.slice(0, 12)}. Only evaluations with the same identity are compared.`}><dl className="grid grid-cols-2 gap-5 text-sm"><Fact label="Dataset">{d.dataset ? <Link href={`/lab/benchmarks/${d.dataset.id}`} className="text-gold-hi hover:underline">{d.protocol.dataset} v{d.protocol.dataset_version}</Link> : d.protocol.dataset}</Fact><Fact label="Cases">{d.protocol.cases}{d.protocol.sample_seed !== null && `, sample seed ${d.protocol.sample_seed}`}</Fact><Fact label="Temperature">{d.protocol.temperature ?? "Provider's default"}</Fact><Fact label="Longest answer">{integer(d.protocol.max_tokens)} tokens</Fact><Fact label="Confidence">{title(d.protocol.confidence)}</Fact><Fact label="Seed">{d.seed}</Fact><Fact label="Scoring and metrics">{d.protocol.scoring_version} and {d.protocol.metrics_version}</Fact><Fact label="Dataset hash"><code className="text-xs">{d.protocol.dataset_hash.slice(0, 16)}</code></Fact></dl>{d.protocol.system && <div className="mt-4"><Code title="System message" text={d.protocol.system} /></div>}{d.protocol.excluded.length > 0 && <p className="mt-4 text-[13px] text-gold-hi">Left out because their reference is unusable: {d.protocol.excluded.join(", ")}</p>}</Panel>
              <Panel title="Limits and estimate"><dl className="grid grid-cols-2 gap-5 text-sm"><Fact label="Stop at cost">{money(d.limits.max_cost_usd)}</Fact><Fact label="Stop at tokens">{integer(d.limits.max_total_tokens)}</Fact><Fact label="Requests at once">{d.limits.concurrency}</Fact><Fact label="Time limit and retries">{d.limits.timeout_s} s, {d.limits.max_retries} retries</Fact><Fact label="Estimated before the start">{money(d.estimate.cost_usd_likely)}, at most {money(d.estimate.cost_usd_max)}</Fact><Fact label="Go-ahead given by">{d.authorized_by ?? "Not needed"}</Fact><Fact label="Started">{dateTime(d.started_at)}</Fact><Fact label="Finished">{dateTime(d.finished_at)}</Fact></dl></Panel>
              <Panel title="Repeating this">{d.not_reproducible.length ? <ul className="list-disc space-y-1.5 pl-5 text-sm text-soft">{d.not_reproducible.map((x) => <li key={x}>{x}</li>)}</ul> : <p className="text-sm text-soft">The simulator gives the same answers for the same seed.</p>}{can(...LEAD) && !ACTIVE.includes(d.status) && <Button small variant="ghost" className="mt-5" icon={Trash2} onClick={() => setDialog("delete")}>Delete evaluation</Button>}</Panel>
            </div>}
          </div>
        )}
      </Async>
      <Dialog open={dialog === "resume"} onClose={() => setDialog(null)} title="Resume this evaluation" footer={<><Button onClick={() => setDialog(null)}>Cancel</Button><Button variant="primary" busy={busy} onClick={() => act(() => api.post(p(`/lab/evaluations/${id}/resume`), { max_cost_usd: cost, max_total_tokens: tokens }), "Resumed")}>Resume</Button></>}><div className="space-y-4"><p className="text-sm text-soft">Finished answers are kept. Only the missing ones are requested{e && `: ${e.total - e.done}`}.</p>{e && <div className="grid gap-4 sm:grid-cols-2"><NumberField label="Stop at total cost ($)" optional min={0} step={0.1} value={cost} onChange={setCost} hint={`Empty keeps ${money(e.limits.max_cost_usd)}`} /><NumberField label="Stop at total tokens" optional min={1} value={tokens} onChange={setTokens} hint={`Empty keeps ${integer(e.limits.max_total_tokens)}`} /></div>}</div></Dialog>
      <Confirm open={dialog === "delete"} onClose={() => setDialog(null)} title="Delete this evaluation?" action="Delete evaluation" onConfirm={async () => { await api.delete(p(`/lab/evaluations/${id}`)); toast("Deleted"); router.push("/lab/history"); }}><p>All its answers are removed. Comparisons that used it will no longer show it.</p></Confirm>
    </>
  );
}
