"use client";

import { useState } from "react";
import { EvaluationTable } from "@/components/lab-parts";
import { PageHeader } from "@/components/shell";
import { Async, ButtonLink, Empty, Field, Pager, Panel, Select } from "@/components/ui";
import { query } from "@/lib/api";
import { title } from "@/lib/format";
import { useApi, useQueryState } from "@/lib/hooks";
import { CATEGORY } from "@/lib/lab";
import { BUILD, useSession } from "@/lib/session";
import type { LabEvaluationRow, LabModel } from "@/lib/types";

const LIMIT = 25;
export default function LabHistoryPage() {
  const { p, can } = useSession();
  const [f, set] = useQueryState({ capability: "", profile_id: "", status: "" });
  const [offset, setOffset] = useState(0);
  const models = useApi<LabModel[]>(p("/lab/models"));
  const rows = useApi<LabEvaluationRow[]>(p(`/lab/evaluations${query({ ...f, limit: 500 })}`), (d) => (d.some((e) => ["queued", "running"].includes(e.status)) ? 3000 : false));
  const change = (n: Partial<typeof f>) => { setOffset(0); set(n); };
  return (
    <>
      <PageHeader title="Evaluation history" subtitle="Every evaluation with the exact settings it used" actions={can(...BUILD) && <ButtonLink variant="primary" href="/lab/evaluations/new">New evaluation</ButtonLink>} />
      <div className="mb-4 grid gap-4 sm:grid-cols-3">
        <Field label="Capability">{(x) => <Select {...x} value={f.capability} onChange={(e) => change({ capability: e.target.value })}><option value="">All</option>{Object.values(CATEGORY).flatMap((c) => c.keys).map((k) => <option key={k} value={k}>{title(k)}</option>)}</Select>}</Field>
        <Field label="Model">{(x) => <Select {...x} value={f.profile_id} onChange={(e) => change({ profile_id: e.target.value })}><option value="">All</option>{models.data?.map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}</Select>}</Field>
        <Field label="State">{(x) => <Select {...x} value={f.status} onChange={(e) => change({ status: e.target.value })}><option value="">All</option>{["completed", "running", "queued", "stopped", "interrupted", "failed", "cancelled"].map((s) => <option key={s} value={s}>{title(s)}</option>)}</Select>}</Field>
      </div>
      <Async resource={rows}>{(d) => <Panel flush><EvaluationTable rows={d.slice(offset, offset + LIMIT)} empty={<Empty title="No evaluation matches" />} /><Pager total={d.length} limit={LIMIT} offset={offset} onChange={setOffset} /></Panel>}</Async>
    </>
  );
}
