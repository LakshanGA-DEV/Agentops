"use client";

import { FlaskConical } from "lucide-react";
import Link from "next/link";
import { Scope, span } from "@/components/lab-parts";
import { PageHeader } from "@/components/shell";
import { Async, ButtonLink, Notice, Panel, Status, Table } from "@/components/ui";
import { percent } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import { CATEGORY } from "@/lib/lab";
import { BUILD, useSession } from "@/lib/session";
import type { LabCoverage } from "@/lib/types";

const pageOf = (key: string) => Object.entries(CATEGORY).find(([, v]) => v.keys.includes(key))?.[0];

export default function CapabilitiesPage() {
  const { p, can } = useSession();
  const coverage = useApi<LabCoverage>(p("/lab/coverage"));
  return (
    <>
      <PageHeader title="Capability evaluation" subtitle="What was measured, what was not, and what cannot be" actions={can(...BUILD) && <ButtonLink variant="primary" icon={FlaskConical} href="/lab/evaluations/new">New evaluation</ButtonLink>} />
      <Async resource={coverage}>
        {(d) => (
          <div className="space-y-4">
            <Notice title="There is no overall score">Each row uses its own tasks and its own scoring. An average across them would depend on weights that nobody can defend, so none is computed.</Notice>
            {d.capabilities.map((c) => (
              <Panel key={c.key} title={c.name} actions={pageOf(c.key) && <Link href={`/lab/${pageOf(c.key)}`} className="text-[13px] text-gold-hi hover:underline">Results</Link>}>
                <Scope measures={c.measures} not={c.not_measured} />
                <Table caption={`${c.name} by model`} rows={d.models} rowKey={(m) => m.id} columns={[
                  { key: "m", header: "Model", cell: (m) => <Link href={`/lab/models/${m.id}`} className="font-medium hover:text-gold-hi">{m.name}</Link> }, { key: "s", header: "State", cell: (m) => <Status value={m.cells[c.key]!.status} /> },
                  { key: "r", header: "Results", cell: (m) => { const cell = m.cells[c.key]!; return cell.results.length ? <ul className="space-y-1 text-[13px]">{cell.results.map((r) => <li key={r.evaluation_id}><Link className="hover:text-gold-hi" href={`/lab/evaluations/${r.evaluation_id}`}>{r.dataset}: <span className="num font-medium">{percent(r.rate)}</span> <span className="text-mute">({span(r.interval)})</span></Link></li>)}</ul> : <span className="text-[13px] text-mute">{cell.reason}</span>; } },
                ]} />
              </Panel>
            ))}
          </div>
        )}
      </Async>
    </>
  );
}
