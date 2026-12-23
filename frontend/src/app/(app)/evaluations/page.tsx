"use client";

import { BadgeCheck, Plus, UserCheck } from "lucide-react";
import Link from "next/link";
import { useRange } from "@/components/range";
import { PageHeader } from "@/components/shell";
import { Async, Badge, Button, ButtonLink, Empty, Meter, Nature, Notice, Panel, Status, Table, Tabs, useToast } from "@/components/ui";
import { api, query } from "@/lib/api";
import { ago, integer, percent, title } from "@/lib/format";
import { useAction, useApi, useQueryState } from "@/lib/hooks";
import { BUILD, useSession } from "@/lib/session";
import type { EvaluatorRow, RunRow } from "@/lib/types";

interface Agreement {
  reviews: number; evaluators: { evaluator: string; nature: string; pairs: number; agreement: number; kappa: number | null }[];
  disagreements: { run_id: string; number: number; reviewer: string; evaluator: string; human: boolean; automated: boolean; comment: string; created_at: string }[];
}

function Evaluators() {
  const { p, can } = useSession();
  const toast = useToast();
  const { busy, run } = useAction();
  const list = useApi<EvaluatorRow[]>(p("/evaluators"));
  const add = () => run(async () => { const { added } = await api.post<{ added: number }>(p("/evaluators/defaults")); toast(`${added} evaluators added`); await list.reload(); }, (e) => toast(e, "crimson"));
  return (
    <Async resource={list}>
      {(rows) => (
        <Panel flush>
          <Table caption="Evaluators" rows={rows} rowKey={(e) => e.id} href={(e) => `/evaluations/${e.id}`}
            empty={<Empty icon={BadgeCheck} title="No evaluators yet" action={can(...BUILD) && <><Button variant="primary" busy={busy} onClick={add}>Add the starter set</Button><ButtonLink href="/evaluations/new">Create one</ButtonLink></>}>The starter set checks the answer, the tools used and the output format.</Empty>}
            columns={[
              { key: "n", header: "Evaluator", cell: (e) => <span><span className="block font-medium">{e.name}</span><span className="block max-w-md truncate text-[13px] text-mute">{e.description}</span></span> },
              { key: "k", header: "Kind", cell: (e) => <Nature value={e.nature} /> },
              { key: "c", header: "Category", hide: "md", cell: (e) => title(e.category) },
              { key: "v", header: "Version", align: "right", hide: "lg", cell: (e) => e.version?.number },
              { key: "s", header: "Scored", align: "right", cell: (e) => integer(e.scored) },
              { key: "m", header: "Mean score", align: "right", hide: "sm", cell: (e) => e.mean_score?.toFixed(2) ?? "n/a" },
              { key: "p", header: "Pass rate", cell: (e) => <span className="flex min-w-32 items-center gap-2.5"><Meter value={e.pass_rate} label={`${e.name} pass rate`} tone={e.nature === "subjective" ? "violet" : "azure"} /><span className="num w-12 text-right text-[13px]">{percent(e.pass_rate, 0)}</span></span> },
              { key: "a", header: "State", hide: "lg", cell: (e) => (e.archived ? <Badge>Archived</Badge> : <Status value="active" />) },
            ]} />
        </Panel>
      )}
    </Async>
  );
}

function Results() {
  const { p } = useSession();
  const range = useRange("30");
  const runs = useApi<{ total: number; items: RunRow[] }>(p("/runs" + query({ ...range, outcome: "fail", limit: 25 })), 10_000);
  return (
    <Async resource={runs}>
      {(d) => (
        <Panel flush title="Runs that did not pass" note={`${integer(d.total)} in the last 30 days`} actions={<ButtonLink small variant="ghost" href="/traces?outcome=fail">Open in Traces</ButtonLink>}>
          <Table caption="Runs that did not pass" rows={d.items} rowKey={(r) => r.id} href={(r) => `/traces/${r.id}?tab=evaluations`} empty={<Empty icon={BadgeCheck} title="Nothing failed" />} columns={[
            { key: "r", header: "Run", cell: (r) => <span className="num font-medium">#{r.number}</span> },
            { key: "t", header: "Task", cell: (r) => <span className="block max-w-md truncate">{r.preview}</span> },
            { key: "a", header: "Agent", hide: "sm", cell: (r) => r.agent_name },
            { key: "f", header: "Main cause", cell: (r) => (r.primary_failure ? title(r.primary_failure) : <span className="text-mute">Unclassified</span>) },
            { key: "w", header: "When", hide: "md", cell: (r) => <span className="whitespace-nowrap text-mute">{ago(r.started_at)}</span> },
          ]} />
        </Panel>
      )}
    </Async>
  );
}

function Reviews() {
  const { p } = useSession();
  const queue = useApi<(RunRow & { reason: string })[]>(p("/reviews/queue"));
  const agreement = useApi<Agreement>(p("/reviews/agreement"));
  return (
    <div className="space-y-4">
      <Async resource={queue}>
        {(rows) => (
          <Panel flush title="Worth a human look" note="Scores disagree with each other, or a run failed for no known reason">
            <Table caption="Review queue" rows={rows} rowKey={(r) => r.id} href={(r) => `/traces/${r.id}?tab=evaluations`} empty={<Empty icon={UserCheck} title="Nothing is waiting for review" />} columns={[
              { key: "r", header: "Run", cell: (r) => <span className="num font-medium">#{r.number}</span> },
              { key: "a", header: "Agent", cell: (r) => r.agent_name },
              { key: "w", header: "Why", cell: (r) => <span className="text-soft">{r.reason}</span> },
              { key: "t", header: "Task", hide: "md", cell: (r) => <span className="block max-w-sm truncate text-mute">{r.preview}</span> },
            ]} />
          </Panel>
        )}
      </Async>
      <Async resource={agreement}>
        {(d) => (
          <div className="grid gap-4 xl:grid-cols-2">
            <Panel flush title="Agreement with people" note={`From ${d.reviews} reviews. Kappa corrects for chance: 0 is chance, 1 is perfect.`}>
              <Table caption="Agreement" rows={d.evaluators} rowKey={(e) => e.evaluator} empty={<p className="px-5 pb-5 text-sm text-soft">Review some runs to see how well the automated scores match.</p>} columns={[
                { key: "e", header: "Evaluator", cell: (e) => e.evaluator }, { key: "n", header: "Kind", hide: "sm", cell: (e) => <Nature value={e.nature} /> }, { key: "p", header: "Compared", align: "right", cell: (e) => e.pairs },
                { key: "a", header: "Agreement", align: "right", cell: (e) => percent(e.agreement, 0) }, { key: "k", header: "Kappa", align: "right", cell: (e) => e.kappa?.toFixed(2) ?? "n/a" },
              ]} />
            </Panel>
            <Panel title="Disagreements">
              {d.disagreements.length ? <ul className="space-y-3 text-sm">{d.disagreements.map((x, i) => <li key={i}><Link href={`/traces/${x.run_id}?tab=evaluations`} className="font-medium text-gold-hi hover:underline">Run #{x.number}</Link>: {x.reviewer} said it {x.human ? "passed" : "failed"}, {x.evaluator} said it {x.automated ? "passed" : "failed"}.{x.comment && <span className="block text-[13px] text-soft">{x.comment}</span>}</li>)}</ul> : <p className="text-sm text-soft">None recorded.</p>}
            </Panel>
          </div>
        )}
      </Async>
    </div>
  );
}

export default function EvaluationsPage() {
  const { can } = useSession();
  const [f, set] = useQueryState({ tab: "evaluators" });
  return (
    <>
      <PageHeader title="Evaluations" subtitle="Checks on what agents produce, and checks on the checks" actions={can(...BUILD) && <ButtonLink href="/evaluations/new" variant="primary" icon={Plus}>Create evaluator</ButtonLink>} />
      <div className="mb-4"><Tabs label="Evaluation sections" value={f.tab} onChange={(tab) => set({ tab })} items={[{ id: "evaluators", label: "Evaluators" }, { id: "results", label: "Failed runs" }, { id: "reviews", label: "Human review" }]} /></div>
      {f.tab === "evaluators" && <><Evaluators /><div className="mt-4"><Notice>These evaluate whole agents. To evaluate a model on its own, open the <Link href="/lab" className="text-gold-hi underline underline-offset-4">Model Intelligence Lab</Link>.</Notice></div></>}
      {f.tab === "results" && <Results />}
      {f.tab === "reviews" && <Reviews />}
    </>
  );
}
