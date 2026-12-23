"use client";

import { Bot, LayoutGrid, Plus, Rows3 } from "lucide-react";
import Link from "next/link";
import { PageHeader } from "@/components/shell";
import { Async, Badge, Button, ButtonLink, Empty, IconButton, Meter, Panel, SearchBox, Status, Table, Tabs, type Column } from "@/components/ui";
import { ago, compact, duration, money, percent } from "@/lib/format";
import { useApi, useQueryState } from "@/lib/hooks";
import { BUILD, useSession } from "@/lib/session";
import type { AgentRow } from "@/lib/types";

const KIND: Record<string, string> = { model: "Runs here", http: "Endpoint", sdk: "SDK" };

const COLUMNS: Column<AgentRow>[] = [
  { key: "name", header: "Agent", cell: (a) => <span><span className="block font-medium">{a.name}</span><span className="block max-w-72 truncate text-[13px] text-mute">{a.description || KIND[a.kind]}</span></span> },
  { key: "status", header: "Status", cell: (a) => (a.active_runs ? <Status value="running" /> : <Status value={a.status} />) },
  { key: "model", header: "Model", hide: "md", cell: (a) => <span className="text-soft">{a.model || KIND[a.kind]}</span> },
  { key: "version", header: "Version", hide: "lg", align: "right", cell: (a) => a.version },
  { key: "rate", header: "Success", cell: (a) => <span className="flex min-w-32 items-center gap-2.5"><Meter value={a.stats.success_rate} label={`${a.name} success rate`} tone="mint" /><span className="num w-12 text-right text-[13px]">{percent(a.stats.success_rate)}</span></span> },
  { key: "runs", header: "Runs", align: "right", cell: (a) => compact(a.stats.runs) },
  { key: "latency", header: "Median time", align: "right", hide: "lg", cell: (a) => duration(a.stats.latency_p50_ms) },
  { key: "cost", header: "Est. cost", align: "right", hide: "lg", cell: (a) => money(a.stats.cost_usd) },
  { key: "last", header: "Last run", hide: "md", cell: (a) => <span className="whitespace-nowrap text-mute">{ago(a.last_run_at)}</span> },
];

function Card({ agent: a }: { agent: AgentRow }) {
  return (
    <Link href={`/agents/${a.id}`} className="panel block p-5 transition-colors hover:!border-gold/60">
      <span className="flex items-start gap-3">
        <span className="grid size-10 shrink-0 place-items-center rounded-lg border border-crimson/50 bg-crimson/12 text-crimson"><Bot className="size-5" aria-hidden /></span>
        <span className="min-w-0 flex-1"><span className="block truncate font-semibold">{a.name}</span><span className="block truncate text-[13px] text-mute">{a.model || KIND[a.kind]} · v{a.version}</span></span>
        {a.active_runs ? <Status value="running" /> : <Status value={a.status} />}
      </span>
      <span className="mt-3 line-clamp-2 min-h-10 text-[13px] text-soft">{a.description}</span>
      <span className="mt-3 flex items-center gap-3"><Meter value={a.stats.success_rate} label={`${a.name} success rate`} tone="mint" /><span className="num text-sm font-semibold">{percent(a.stats.success_rate)}</span></span>
      <span className="num mt-3 flex justify-between text-[13px] text-mute"><span>{compact(a.stats.runs)} runs</span><span>{duration(a.stats.latency_p50_ms)}</span><span>{money(a.stats.cost_usd)}</span></span>
      {a.tags.length > 0 && <span className="mt-3 flex flex-wrap gap-1.5">{a.tags.map((t) => <Badge key={t}>{t}</Badge>)}</span>}
    </Link>
  );
}

export default function AgentsPage() {
  const { p, can } = useSession();
  const agents = useApi<AgentRow[]>(p("/agents"), 15_000);
  const [f, set] = useQueryState({ tab: "all", q: "", view: "table" });
  const needle = f.q.toLowerCase();
  return (
    <>
      <PageHeader title="Agents" subtitle="Every agent you run here or connect" actions={can(...BUILD) && <ButtonLink href="/agents/new" variant="primary" icon={Plus}>Create agent</ButtonLink>} />
      <Async resource={agents}>
        {(list) => {
          const active = list.filter((a) => a.status === "active");
          const rows = (f.tab === "all" ? list : list.filter((a) => a.status === f.tab)).filter((a) => !needle || `${a.name} ${a.description} ${a.model} ${a.framework} ${a.tags.join(" ")}`.toLowerCase().includes(needle));
          if (!list.length) return <div className="panel"><Empty icon={Bot} title="No agents yet" action={can(...BUILD) && <><ButtonLink href="/agents/new" variant="primary">Create an agent</ButtonLink><ButtonLink href="/developer">Connect one with the SDK</ButtonLink></>}>The built-in simulator needs no API key, so you can try the whole workflow now.</Empty></div>;
          return (
            <>
              <div className="mb-4 flex flex-wrap items-center gap-3">
                <Tabs label="Agent status" value={f.tab} onChange={(tab) => set({ tab })} items={[{ id: "all", label: "All", count: list.length }, { id: "active", label: "Active", count: active.length }, { id: "inactive", label: "Inactive", count: list.length - active.length }]} />
                <SearchBox className="min-w-52 flex-1 sm:max-w-xs" placeholder="Search agents" value={f.q} onChange={(q) => set({ q })} />
                <span className="ml-auto flex gap-1" role="group" aria-label="Layout">
                  <IconButton label="Table" icon={Rows3} aria-pressed={f.view === "table"} onClick={() => set({ view: "table" })} className={f.view === "table" ? "bg-gold/15 !text-gold-hi" : ""} />
                  <IconButton label="Cards" icon={LayoutGrid} aria-pressed={f.view === "cards"} onClick={() => set({ view: "cards" })} className={f.view === "cards" ? "bg-gold/15 !text-gold-hi" : ""} />
                </span>
              </div>
              {!rows.length ? <div className="panel"><Empty title="No agent matches" action={<Button onClick={() => set({ q: "", tab: "all" })}>Clear filters</Button>} /></div>
                : f.view === "cards" ? <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">{rows.map((a) => <Card key={a.id} agent={a} />)}</div>
                : <Panel flush><Table caption="Agents" columns={COLUMNS} rows={rows} rowKey={(a) => a.id} href={(a) => `/agents/${a.id}`} /></Panel>}
            </>
          );
        }}
      </Async>
    </>
  );
}
