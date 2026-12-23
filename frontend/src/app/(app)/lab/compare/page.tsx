"use client";

import { useState } from "react";
import { ComparisonOf, latest } from "@/components/lab-parts";
import { PageHeader } from "@/components/shell";
import { Async, Button, Checkbox, Empty, Field, Panel, Select, SyntheticBadge } from "@/components/ui";
import { dateTime, percent } from "@/lib/format";
import { useApi, useQueryState } from "@/lib/hooks";
import { useSession } from "@/lib/session";
import type { LabEvaluationRow } from "@/lib/types";

export default function LabComparePage() {
  const { p } = useSession();
  const [f, set] = useQueryState({ ids: "" });
  const [dataset, setDataset] = useState("");
  const all = useApi<LabEvaluationRow[]>(p("/lab/evaluations?status=completed&limit=500"));
  const ids = f.ids.split(",").filter(Boolean);
  return (
    <>
      <PageHeader title="Model comparison" subtitle="Same questions, same settings, different models" />
      <Async resource={all}>
        {(rows) => {
          if (rows.length < 2) return <div className="panel"><Empty title="Two finished evaluations are needed" /></div>;
          const groups = latest(rows).filter((g) => g.rows.length > 1);
          const names = [...new Set(rows.map((e) => e.protocol.dataset))].sort();
          const list = rows.filter((e) => !dataset || e.protocol.dataset === dataset);
          return (
            <div className="space-y-4">
              <Panel title="Choose two to six evaluations" note={`${ids.length} chosen`} actions={ids.length > 0 && <Button small variant="ghost" onClick={() => set({ ids: "" })}>Clear</Button>}>
                {groups.length > 0 && <div className="mb-5"><h3 className="mb-2 text-[13px] text-soft">Ready to compare: the newest of each model under equal settings</h3><div className="flex flex-wrap gap-2">{groups.slice(0, 12).map((g) => <Button key={g.key} small className="max-w-full !shrink !whitespace-normal text-left" onClick={() => set({ ids: g.rows.map((e) => e.id).join(",") })}>{g.dataset}: {g.rows.length} models</Button>)}</div></div>}
                <details open={ids.length < 2}><summary className="mb-3 text-sm text-gold-hi">Choose one by one</summary>
                  <Field label="Dataset" className="mb-4 max-w-sm">{(x) => <Select {...x} value={dataset} onChange={(e) => setDataset(e.target.value)}><option value="">All</option>{names.map((n) => <option key={n}>{n}</option>)}</Select>}</Field>
                  <div className="grid max-h-72 gap-2.5 overflow-y-auto pr-2 lg:grid-cols-2">{list.map((e) => <Checkbox key={e.id} checked={ids.includes(e.id)} disabled={!ids.includes(e.id) && ids.length >= 6} onChange={(v) => set({ ids: (v ? [...ids, e.id] : ids.filter((x) => x !== e.id)).join(",") })}><span className="flex flex-wrap items-center gap-2">{e.model_name}, {e.protocol.dataset} <span className="num">{percent(e.rate, 0)}</span>{e.synthetic && <SyntheticBadge />}</span><span className="block text-[13px] text-mute">{dateTime(e.created_at)}, settings {e.protocol_hash.slice(0, 6)}</span></Checkbox>)}</div></details>
              </Panel>
              {ids.length > 1 ? <ComparisonOf key={f.ids} ids={ids} /> : <p className="px-1 text-sm text-mute">Choose at least two.</p>}
            </div>
          );
        }}
      </Async>
    </>
  );
}
