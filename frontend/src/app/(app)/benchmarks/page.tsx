"use client";

import { Plus, SquareActivity } from "lucide-react";
import { PageHeader } from "@/components/shell";
import { Async, ButtonLink, Empty, Meter, Panel, SearchBox, Status, Table } from "@/components/ui";
import { ago, integer, percent } from "@/lib/format";
import { useApi, useQueryState } from "@/lib/hooks";
import { BUILD, useSession } from "@/lib/session";
import type { BenchmarkRow } from "@/lib/types";

export default function BenchmarksPage() {
  const { p, can } = useSession();
  const [f, set] = useQueryState({ q: "" });
  const list = useApi<BenchmarkRow[]>(p("/benchmarks"), (rows) => (rows.some((b) => ["queued", "running"].includes(b.status)) ? 2000 : 20_000));
  return (
    <>
      <PageHeader title="Benchmarks" subtitle="Run agents on the same tasks, several times, and compare" actions={can(...BUILD) && <ButtonLink href="/benchmarks/new" variant="primary" icon={Plus}>New benchmark</ButtonLink>} />
      <Async resource={list}>
        {(rows) => rows.length ? (
          <>
            <SearchBox className="mb-4 max-w-sm" placeholder="Search benchmarks" value={f.q} onChange={(q) => set({ q })} />
            <Panel flush>
              <Table caption="Benchmarks" rows={rows.filter((b) => `${b.name} ${b.labels.join(" ")} ${b.dataset.name}`.toLowerCase().includes(f.q.toLowerCase()))} rowKey={(b) => b.id} href={(b) => `/benchmarks/${b.id}`} columns={[
                { key: "n", header: "Benchmark", cell: (b) => <span><span className="block font-medium">{b.name}</span><span className="block max-w-md truncate text-[13px] text-mute">{b.labels.join(", ")}</span></span> },
                { key: "s", header: "Status", cell: (b) => (["queued", "running"].includes(b.status) ? <span className="flex min-w-36 items-center gap-2"><Meter value={b.total ? b.done / b.total : 0} label={`${b.name} progress`} /><span className="num text-xs">{b.done}/{b.total}</span></span> : <Status value={b.status} />) },
                { key: "d", header: "Dataset", hide: "md", cell: (b) => <span className="text-soft">{b.dataset.name} v{b.dataset.version}</span> },
                { key: "r", header: "Runs", align: "right", cell: (b) => integer(b.total) }, { key: "t", header: "Trials", align: "right", hide: "sm", cell: (b) => b.trials },
                { key: "p", header: "Success", align: "right", cell: (b) => percent(b.success_rate) },
                { key: "a", header: "Started", hide: "lg", cell: (b) => <span className="whitespace-nowrap text-mute">{ago(b.created_at)}</span> },
              ]} />
            </Panel>
          </>
        ) : <div className="panel"><Empty icon={SquareActivity} title="No benchmarks yet" action={can(...BUILD) && <ButtonLink href="/benchmarks/new" variant="primary">Set one up</ButtonLink>}>Choose a dataset, one or more agents and how often to repeat each task.</Empty></div>}
      </Async>
    </>
  );
}
