"use client";

import { Archive, ArchiveRestore, Pencil, RotateCcw } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { Histogram } from "@/components/charts";
import { EvaluatorForm } from "@/components/evaluator-form";
import { PageHeader } from "@/components/shell";
import { Async, Badge, Button, Code, Fact, Nature, Notice, Panel, Table, useToast } from "@/components/ui";
import { api } from "@/lib/api";
import { dateTime, integer, percent, points, title } from "@/lib/format";
import { useAction, useApi, useQueryState } from "@/lib/hooks";
import { BUILD, useSession } from "@/lib/session";
import type { EvaluatorDetail, PairedDifference } from "@/lib/types";

interface Validation {
  versions: { version: number; scored: number; self_judged: number; human_pairs: number; agreement: number | null; agreement_interval: [number, number] | null; kappa: number | null; enough_evidence: boolean; repeated_runs: number; same_verdict_on_repeat: number | null; score_spread_on_repeat: number | null; judge_models: string[] }[];
  version_changes: (PairedDifference & { from: number; to: number })[];
  reviewers: { count: number; shared_judgements: number; agreement: number | null; mean_kappa: number | null }; needs_adjudication: string[]; notes: string[];
}

function ValidationPanel({ id }: { id: string }) {
  const { p } = useSession();
  const v = useApi<Validation>(p(`/evaluators/${id}/validation`));
  return (
    <Async resource={v}>
      {(d) => (
        <div className="space-y-4">
          <Panel flush title="Can this evaluator be trusted?" note="Compared with human reviews of the same runs">
            <Table caption="Validation by version" rows={[...d.versions].reverse()} rowKey={(x) => String(x.version)} columns={[
              { key: "v", header: "Version", cell: (x) => <span className="font-medium">{x.version}</span> },
              { key: "a", header: "Agrees with people", cell: (x) => x.agreement === null ? <span className="text-mute">No reviewed runs</span> : <span className="num">{percent(x.agreement, 0)}{x.agreement_interval && <span className="text-mute"> ({percent(x.agreement_interval[0], 0)} to {percent(x.agreement_interval[1], 0)})</span>}</span> },
              { key: "n", header: "Reviewed runs", align: "right", cell: (x) => x.human_pairs },
              { key: "k", header: "Cohen's kappa", align: "right", cell: (x) => x.kappa?.toFixed(2) ?? "n/a" },
              { key: "e", header: "Evidence", cell: (x) => <Badge tone={x.enough_evidence ? "mint" : "gold"}>{x.enough_evidence ? "Enough" : "Too little"}</Badge> },
              { key: "r", header: "Same verdict when repeated", align: "right", hide: "md", cell: (x) => x.repeated_runs ? `${percent(x.same_verdict_on_repeat, 0)} of ${x.repeated_runs}` : "Not repeated" },
              { key: "s", header: "Judged itself", align: "right", hide: "lg", cell: (x) => integer(x.self_judged) },
            ]} />
          </Panel>
          <div className="grid gap-4 lg:grid-cols-2">
            <Panel title="Change between versions" note="On runs that both versions scored">
              {d.version_changes.length ? <ul className="space-y-2 text-sm">{d.version_changes.map((c) => <li key={c.to}>Version {c.from} to {c.to}: mean score {points(c.difference)}, 95% interval {points(c.low)} to {points(c.high)} over {c.tasks} runs.</li>)}</ul> : <p className="text-sm text-soft">No run was scored by two versions, so a change between them cannot be measured.</p>}
            </Panel>
            <Panel title="Do reviewers agree with each other?">
              {d.reviewers.shared_judgements ? <dl className="grid grid-cols-3 gap-4 text-sm"><Fact label="Reviewers">{d.reviewers.count}</Fact><Fact label="Agreement">{percent(d.reviewers.agreement, 0)} of {d.reviewers.shared_judgements}</Fact><Fact label="Mean kappa">{d.reviewers.mean_kappa?.toFixed(2) ?? "n/a"}</Fact></dl> : <p className="text-sm text-soft">No run has been reviewed by two people yet.</p>}
              {d.needs_adjudication.length > 0 && <div className="mt-4"><Notice tone="gold" title="Reviewers disagree">Decide these together: {d.needs_adjudication.slice(0, 8).map((run, i) => <span key={run}>{i > 0 && ", "}<Link className="text-gold-hi underline underline-offset-4" href={`/traces/${run}?tab=evaluations`}>run {i + 1}</Link></span>)}. They are left out of the figures above until then.</Notice></div>}
            </Panel>
          </div>
          <ul className="list-disc space-y-1 pl-5 text-[13px] text-mute">{d.notes.map((n) => <li key={n}>{n}</li>)}</ul>
        </div>
      )}
    </Async>
  );
}

export default function EvaluatorPage() {
  const { id } = useParams<{ id: string }>();
  const { p, can } = useSession();
  const toast = useToast();
  const { busy, run } = useAction();
  const [f, set] = useQueryState({ edit: "" });
  const evaluator = useApi<EvaluatorDetail>(p(`/evaluators/${id}`));
  const e = evaluator.data;
  const act = (work: () => Promise<unknown>, text: string) => run(async () => { await work(); toast(text); await evaluator.reload(); }, (x) => toast(x, "crimson"));
  return (
    <>
      <PageHeader back={{ href: "/evaluations?tab=evaluators", label: "Evaluations" }} title={<>{e?.name ?? "Evaluator"}{e && <Nature value={e.nature} />}{e?.archived && <Badge>Archived</Badge>}</>} subtitle={e?.description}
        actions={e && can(...BUILD) && !f.edit && <><Button variant="ghost" busy={busy} icon={e.archived ? ArchiveRestore : Archive} onClick={() => act(() => api.patch(p(`/evaluators/${id}`), { archived: !e.archived }), e.archived ? "Restored" : "Archived")}>{e.archived ? "Restore" : "Archive"}</Button><Button icon={Pencil} onClick={() => set({ edit: "1" })}>New version</Button></>} />
      <Async resource={evaluator}>
        {(data) => {
          if (f.edit) return <EvaluatorForm key={data.versions.length} evaluator={data} />;
          const current = data.versions.find((v) => v.current);
          return (
            <div className="space-y-4">
              <div className="grid gap-4 lg:grid-cols-2">
                <Panel title="Current version"><dl className="grid grid-cols-2 gap-4 text-sm sm:grid-cols-3"><Fact label="Type">{title(data.type)}</Fact><Fact label="Category">{title(data.category)}</Fact><Fact label="Passing score">{current?.threshold}</Fact></dl><div className="mt-4"><Code title="Settings" text={JSON.stringify(current?.config ?? {}, null, 2)} max="14rem" /></div></Panel>
                <Panel title="Scores given" note="All versions">{data.distribution.some((d) => d.count) ? <Histogram data={data.distribution} height={230} /> : <p className="text-sm text-soft">It has not scored anything yet.</p>}</Panel>
              </div>
              <ValidationPanel id={id} />
              <Panel flush title="Versions">
                <Table caption="Evaluator versions" rows={data.versions} rowKey={(v) => v.id} columns={[
                  { key: "n", header: "Version", cell: (v) => <span className="flex items-center gap-2 font-medium">{v.number}{v.current && <Badge tone="gold">Current</Badge>}</span> },
                  { key: "note", header: "Note", cell: (v) => <span className="text-soft">{v.note}</span> },
                  { key: "t", header: "Passing score", align: "right", cell: (v) => v.threshold },
                  { key: "c", header: "Scored", align: "right", cell: (v) => integer(v.usage?.count ?? 0) },
                  { key: "m", header: "Mean", align: "right", cell: (v) => v.usage?.mean?.toFixed(2) ?? "n/a" },
                  { key: "d", header: "Created", hide: "md", cell: (v) => <span className="text-mute">{dateTime(v.created_at)}</span> },
                  { key: "x", header: "Action", cell: (v) => (!v.current && can(...BUILD) ? <Button small variant="ghost" icon={RotateCcw} busy={busy} onClick={() => act(() => api.post(p(`/evaluators/${id}/versions/${v.id}/activate`)), `Version ${v.number} is now current`)}>Use this version</Button> : null) },
                ]} />
              </Panel>
            </div>
          );
        }}
      </Async>
    </>
  );
}
