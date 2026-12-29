"use client";

import { Activity, Check, Coins, FlaskConical, HeartPulse, Layers, LockKeyhole, OctagonX, Play, Timer, X } from "lucide-react";
import Link from "next/link";
import { FailureDonut, Legend, RunTrend } from "@/components/charts";
import { FirstSteps } from "@/components/first-steps";
import { AgentGlobe } from "@/components/globe";
import { MetricCard } from "@/components/metric";
import { RangePicker, useRange } from "@/components/range";
import { PageHeader } from "@/components/shell";
import { Async, ButtonLink, Empty, Meter, Notice, Panel, Status } from "@/components/ui";
import { query } from "@/lib/api";
import { ago, change, compact, duration, integer, money, percent, points, title } from "@/lib/format";
import { useApi, useQueryState } from "@/lib/hooks";
import { useSession } from "@/lib/session";
import type { Overview, RunRow } from "@/lib/types";

function RunIcon({ run }: { run: RunRow }) {
  if (run.outcome === "fail" || run.status === "failed") return <span className="flex items-center gap-1.5 text-[#ff7484]"><X className="size-4" aria-hidden />Failed</span>;
  if (run.status === "completed") return <span className="flex items-center gap-1.5 text-mint"><Check className="size-4" aria-hidden />Completed</span>;
  return <Status value={run.status} />;
}

export default function OverviewPage() {
  const { p, project } = useSession();
  const [filters, setFilters] = useQueryState({ days: "14" });
  const range = useRange(filters.days);
  const overview = useApi<Overview>(p("/analytics/overview" + query(range)), 10_000);

  return (
    <>
      <PageHeader title="Overview" subtitle="Reliability across your AI agents" actions={<RangePicker value={filters.days} onChange={(days) => setFilters({ days })} />} />
      <div className="mb-4 empty:hidden"><FirstSteps /></div>
      <Async resource={overview}>
        {(data) => {
          const { totals: t, previous: b } = data;
          const signed = (v: number | null) => (v === null ? null : `${v > 0 ? "+" : ""}${(v * 100).toFixed(1)}%`);
          const rate = t.success_rate !== null && b.success_rate !== null ? t.success_rate - b.success_rate : null;
          const latency = change(t.latency_mean_ms, b.latency_mean_ms);
          const tokens = (x: typeof t) => (x.input_tokens === null ? null : x.input_tokens + (x.output_tokens ?? 0));
          const running = new Set(data.recent_runs.filter((r) => ["running", "queued"].includes(r.status)).map((r) => r.agent_id));
          if (!t.runs && !data.recent_runs.length) {
            return (
              <div className="panel">
                <Empty icon={Activity} title="No runs yet" action={<><ButtonLink href="/agents/new" variant="primary">Create an agent</ButtonLink><ButtonLink href="/developer">Connect your own agent</ButtonLink></>}>
                  {project.is_demo ? "The demo runs are being executed right now. They will appear in a few seconds." : "Run an agent or send events with the SDK. Every figure on this page is computed from stored runs."}
                </Empty>
              </div>
            );
          }
          return (
            <div className="space-y-4">
              {project.is_demo && <Notice tone="violet" title="Demonstration data">Every run here was really executed, but by a built-in simulator. Model names, latency and prices are fictional and describe no real model.</Notice>}
              <div className="grid grid-cols-2 gap-3 md:grid-cols-3 2xl:grid-cols-6">
                <MetricCard label="Total runs" value={compact(t.runs)} tone="azure" icon={Layers} delta={signed(change(t.runs, b.runs))} note="No earlier period" />
                <MetricCard label="Success rate" value={percent(t.success_rate)} tone="mint" icon={HeartPulse} delta={rate === null ? null : points(rate)} good={rate === null ? null : rate >= 0} note={`${integer(t.successful)} passed`} />
                <MetricCard label="Failed runs" value={compact(t.failed)} tone="crimson" icon={OctagonX} delta={signed(change(t.failed, b.failed))} good={b.failed ? t.failed <= b.failed : null} note={t.unscored ? `${integer(t.unscored)} unscored` : "None unscored"} />
                <MetricCard label="Average latency" value={duration(t.latency_mean_ms)} tone="rose" icon={Timer} delta={signed(latency)} good={latency === null ? null : latency <= 0} note={`P95 ${duration(t.latency_p95_ms)}`} />
                <MetricCard label="Tokens used" value={compact(tokens(t))} tone="gold" icon={Activity} delta={signed(change(tokens(t), tokens(b)))} note={t.usage_coverage === null ? "No usage reported" : `${percent(t.usage_coverage, 0)} of runs complete`} />
                <MetricCard label="Estimated cost" value={money(t.cost_usd)} tone="ember" icon={Coins} delta={signed(change(t.cost_usd, b.cost_usd))} note={t.cost_usd === null ? "No price configured" : `${percent(t.cost_coverage, 0)} of runs priced`} />
              </div>

              <div className="grid items-stretch gap-4 xl:grid-cols-[1fr_330px]">
                <div className="min-w-0 self-center">
                  {data.agents.length ? <AgentGlobe agents={data.agents} failureRate={t.success_rate === null ? null : 1 - t.success_rate} activeIds={running} /> : <Empty title="No agent ran in this period" />}
                </div>
                <Panel title="Latest runs" note={running.size ? undefined : "Refreshes every 10 seconds"} actions={running.size > 0 && <Status value="running" />}>
                  <ul>
                    {data.recent_runs.map((r) => (
                      <li key={r.id} className="border-b border-line/70 last:border-0">
                        <Link href={`/traces/${r.id}`} className="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-3 rounded-sm py-2.5 text-[13px] hover:text-gold-hi">
                          <span className="min-w-0"><span className="num block font-medium">Run #{r.number}</span><span className="block truncate text-mute">{r.agent_name}</span></span>
                          <span className="flex items-center gap-3"><RunIcon run={r} />{r.duration_ms !== null && <span className="num w-14 text-right text-soft">{duration(r.duration_ms)}</span>}</span>
                        </Link>
                      </li>
                    ))}
                  </ul>
                </Panel>
              </div>

              <div className="grid gap-4 lg:grid-cols-2 2xl:grid-cols-[1.25fr_1fr_1.1fr]">
                <Panel title="Run trends" actions={<Legend items={[{ label: "Passed", color: "#f7b52c" }, { label: "Failed", color: "#ff3b52" }]} />}><RunTrend data={data.daily} /></Panel>
                <Panel title="Model performance" note="Success rate" actions={<Link href="/models" className="rounded-sm text-[13px] text-gold-hi hover:underline">Compare</Link>}>
                  {data.models.length ? (
                    <ul className="space-y-4 pt-1">
                      {data.models.slice(0, 5).map((m) => (
                        <li key={m.provider + m.model}>
                          <div className="mb-1.5 flex justify-between gap-3 text-[13px]"><span className="truncate">{m.model}</span><span className="num">{percent(m.success_rate)}<span className="text-mute"> of {compact(m.successful + m.failed)}</span></span></div>
                          <Meter value={m.success_rate} label={`${m.model} success rate`} />
                        </li>
                      ))}
                    </ul>
                  ) : <p className="text-sm text-soft">Runs in this period did not report a model.</p>}
                </Panel>
                <Panel title="Failure breakdown" className="lg:max-2xl:col-span-2" actions={<Link href="/analytics?tab=reliability" className="rounded-sm text-[13px] text-gold-hi hover:underline">Details</Link>}>
                  {data.failures.length ? <FailureDonut data={data.failures} centre={percent(t.success_rate === null ? null : 1 - t.success_rate)} sub={`${integer(t.failed)} runs`} /> : <p className="text-sm text-soft">No failed runs in this period.</p>}
                </Panel>
              </div>

              <div className="grid gap-4 lg:grid-cols-2 2xl:grid-cols-3">
                <Panel title="Agent ranking" note="By success rate. Small samples move a lot.">
                  <ol className="space-y-0">
                    {data.agents.slice(0, 6).map((a, i) => (
                      <li key={a.agent_id} className="border-b border-line/70 last:border-0">
                        <Link href={`/agents/${a.agent_id}`} className="flex items-center gap-3 rounded-sm py-2.5 text-sm hover:text-gold-hi">
                          <span className="num w-5 text-mute">{i + 1}</span><span className="min-w-0 flex-1 truncate">{a.name}</span>
                          <span className="num text-[13px] text-mute">{compact(a.runs)} runs</span><span className="num w-14 text-right">{percent(a.success_rate)}</span>
                        </Link>
                      </li>
                    ))}
                  </ol>
                </Panel>
                <Panel title="Recent failures" actions={<Link href="/traces?outcome=fail" className="rounded-sm text-[13px] text-gold-hi hover:underline">All failures</Link>}>
                  {data.recent_failures.length ? (
                    <ul>
                      {data.recent_failures.slice(0, 5).map((r) => (
                        <li key={r.id} className="border-b border-line/70 last:border-0">
                          <Link href={`/traces/${r.id}`} className="block rounded-sm py-2.5 text-[13px] hover:text-gold-hi">
                            <span className="flex justify-between gap-3"><span className="font-medium">{title(r.primary_failure || "unclassified")}</span><span className="shrink-0 text-mute">{ago(r.started_at)}</span></span>
                            <span className="block truncate text-soft">{r.agent_name}: {r.preview}</span>
                          </Link>
                        </li>
                      ))}
                    </ul>
                  ) : <p className="text-sm text-soft">No failures in this period.</p>}
                </Panel>
                <Panel title="Experiments and approvals" className="lg:max-2xl:col-span-2">
                  <ul className="space-y-1">
                    {data.pending_approvals > 0 && (
                      <li><Link href="/approvals" className="flex items-center gap-3 rounded-md border border-gold/40 bg-gold/8 px-3 py-2.5 text-sm hover:bg-gold/14"><LockKeyhole className="size-4 text-gold" aria-hidden />{data.pending_approvals} {data.pending_approvals === 1 ? "action needs" : "actions need"} your approval</Link></li>
                    )}
                    {data.active_benchmarks.map((x) => (
                      <li key={x.id}><Link href={`/benchmarks/${x.id}`} className="flex items-center gap-3 rounded-md px-3 py-2.5 text-sm hover:bg-white/5"><Play className="size-4 text-gold" aria-hidden /><span className="min-w-0 flex-1 truncate">{x.name}</span><span className="num text-[13px] text-mute">{x.done} of {x.total}</span></Link></li>
                    ))}
                    {data.experiments.map((x) => (
                      <li key={x.id}><Link href={`/experiments/${x.id}`} className="flex items-center gap-3 rounded-md px-3 py-2.5 text-sm hover:bg-white/5"><FlaskConical className="size-4 text-violet" aria-hidden /><span className="min-w-0 flex-1 truncate">{x.code}: {x.title}</span><Status value={x.status} /></Link></li>
                    ))}
                    {!data.experiments.length && !data.active_benchmarks.length && !data.pending_approvals && <li className="text-sm text-soft">Nothing is waiting. <Link href="/experiments" className="text-gold-hi underline underline-offset-4">Plan an experiment</Link></li>}
                  </ul>
                </Panel>
              </div>
              <p className="text-[13px] text-mute">{data.definition}</p>
            </div>
          );
        }}
      </Async>
    </>
  );
}
