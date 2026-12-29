"use client";

import { ArrowLeftRight, Route } from "lucide-react";
import { useEffect, useState } from "react";
import { RangePicker, useRange } from "@/components/range";
import { PageHeader } from "@/components/shell";
import { Async, Button, ButtonLink, Empty, Pager, Panel, SearchBox, Select, Status, Table, type Column } from "@/components/ui";
import { query } from "@/lib/api";
import { ago, dateTime, duration, integer, money, title } from "@/lib/format";
import { useApi, useDebounced, useQueryState } from "@/lib/hooks";
import { useSession } from "@/lib/session";
import type { RunRow } from "@/lib/types";

interface Filters { agents: { id: string; name: string }[]; models: string[]; sources: string[]; failures: string[]; statuses: string[] }
const LIMIT = 40;
const SOURCE: Record<string, string> = { manual: "Manual", benchmark: "Benchmark", security: "Security test", sdk: "SDK", otlp: "OpenTelemetry" };

const COLUMNS: Column<RunRow>[] = [
  { key: "run", header: "Run", cell: (r) => <span className="num font-medium">#{r.number}</span> },
  { key: "task", header: "Task", cell: (r) => <span className="block max-w-56 truncate xl:max-w-60 2xl:max-w-sm" title={r.preview}>{r.preview || "n/a"}</span> },
  { key: "agent", header: "Agent", cell: (r) => <span className="whitespace-nowrap text-soft">{r.agent_name}</span> },
  { key: "status", header: "Result", cell: (r) => <Status value={r.status === "completed" ? (r.outcome === "unscored" ? "completed" : r.outcome) : r.status} /> },
  { key: "failure", header: "Failure", hide: "lg", cell: (r) => <span className="text-soft">{r.primary_failure ? title(r.primary_failure) : ""}</span> },
  { key: "model", header: "Model", hide: "md", cell: (r) => <span className="whitespace-nowrap text-soft">{r.model || "n/a"}</span> },
  { key: "time", header: "Time", align: "right", cell: (r) => duration(r.duration_ms) },
  { key: "tokens", header: "Tokens", align: "right", hide: "lg", cell: (r) => (r.input_tokens === null ? "n/a" : integer(r.input_tokens + (r.output_tokens ?? 0))) },
  { key: "cost", header: "Est. cost", align: "right", hide: "lg", cell: (r) => money(r.cost_usd) },
  { key: "at", header: "Started", hide: "sm", cell: (r) => <span className="whitespace-nowrap text-mute" title={dateTime(r.started_at)}>{ago(r.started_at)}</span> },
];

export default function TracesPage() {
  const { p } = useSession();
  const [f, set] = useQueryState({ q: "", agent_id: "", outcome: "", status: "", model: "", source: "", failure: "", benchmark_id: "", sort: "newest", days: "30", offset: "0" });
  const [text, setText] = useState(f.q);
  const term = useDebounced(text);
  useEffect(() => { if (term !== f.q) set({ q: term, offset: "0" }); }, [term, f.q, set]);
  const range = useRange(f.days);
  const options = useApi<Filters>(p("/analytics/filters"));
  const filters = { q: f.q, agent_id: f.agent_id, outcome: f.outcome, status: f.status, model: f.model, source: f.source, failure: f.failure, benchmark_id: f.benchmark_id, sort: f.sort, offset: f.offset };
  const runs = useApi<{ total: number; items: RunRow[] }>(p("/runs" + query({ ...filters, ...range, limit: LIMIT })), 8_000);
  const pick = (key: "agent_id" | "outcome" | "status" | "model" | "source" | "failure" | "sort") => ({ value: f[key], onChange: (e: { target: { value: string } }) => set({ [key]: e.target.value, offset: "0" }), className: "!w-auto max-w-48" });
  const filtered = f.q || f.agent_id || f.outcome || f.status || f.model || f.source || f.failure || f.benchmark_id;
  const clear = () => { setText(""); set({ q: "", agent_id: "", outcome: "", status: "", model: "", source: "", failure: "", benchmark_id: "", offset: "0" }); };
  return (
    <>
      <PageHeader title="Traces" subtitle="Every recorded run, step by step" actions={<><ButtonLink icon={ArrowLeftRight} href="/traces/compare">Compare two runs</ButtonLink><RangePicker value={f.days} onChange={(d) => set({ days: d, offset: "0" })} /></>} />
      <div className="mb-4 flex flex-wrap items-center gap-2">
        <SearchBox className="min-w-56 flex-1 lg:max-w-sm" placeholder="Search task, answer or run number" value={text} onChange={setText} />
        <Select aria-label="Agent" {...pick("agent_id")}><option value="">All agents</option>{options.data?.agents.map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}</Select>
        <Select aria-label="Outcome" {...pick("outcome")}><option value="">Any outcome</option><option value="pass">Passed</option><option value="fail">Did not pass</option><option value="unscored">Unscored</option></Select>
        <Select aria-label="Status" {...pick("status")}><option value="">Any status</option>{options.data?.statuses.map((s) => <option key={s} value={s}>{title(s)}</option>)}</Select>
        <Select aria-label="Failure category" {...pick("failure")}><option value="">Any failure</option>{options.data?.failures.map((s) => <option key={s} value={s}>{title(s)}</option>)}</Select>
        <Select aria-label="Model" {...pick("model")}><option value="">Any model</option>{options.data?.models.map((m) => <option key={m}>{m}</option>)}</Select>
        <Select aria-label="Source" {...pick("source")}><option value="">Any source</option>{options.data?.sources.map((s) => <option key={s} value={s}>{SOURCE[s] ?? s}</option>)}</Select>
        <Select aria-label="Sort by" {...pick("sort")}><option value="newest">Newest first</option><option value="slowest">Slowest first</option><option value="costliest">Most costly first</option></Select>
        {f.benchmark_id && <Button small onClick={() => set({ benchmark_id: "", offset: "0" })}>From one benchmark ×</Button>}
        {filtered && <Button small variant="ghost" onClick={clear}>Clear</Button>}
      </div>
      <Async resource={runs}>
        {(data) => (
          <Panel flush>
            <Table caption="Runs" columns={COLUMNS} rows={data.items} rowKey={(r) => r.id} href={(r) => `/traces/${r.id}`}
              empty={filtered ? <Empty title="No run matches these filters" action={<Button onClick={clear}>Clear filters</Button>} /> : <Empty icon={Route} title="No runs in this period" action={<ButtonLink href="/agents" variant="primary">Run an agent</ButtonLink>}>Runs from agents, benchmarks and the SDK are listed here.</Empty>} />
            <Pager total={data.total} limit={LIMIT} offset={Number(f.offset)} onChange={(o) => set({ offset: String(o) })} />
          </Panel>
        )}
      </Async>
    </>
  );
}
