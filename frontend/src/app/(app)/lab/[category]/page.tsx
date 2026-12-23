"use client";

import { FlaskConical } from "lucide-react";
import { notFound, useParams } from "next/navigation";
import { ComparisonOf, DetailOf, EvaluationTable, latest, ModelPicker, Scope } from "@/components/lab-parts";
import { PageHeader } from "@/components/shell";
import { Async, ButtonLink, Empty, Field, Notice, Panel, Select, Tabs } from "@/components/ui";
import { useApi, useQueryState } from "@/lib/hooks";
import { CATEGORY } from "@/lib/lab";
import { BUILD, useSession } from "@/lib/session";
import type { LabCatalogue, LabEvaluationRow } from "@/lib/types";

export default function CategoryPage() {
  const { category } = useParams<{ category: string }>();
  const spec = CATEGORY[category];
  if (!spec) notFound();
  const { p, can } = useSession();
  const [f, set] = useQueryState({ set: "", view: "models" });
  const all = useApi<LabEvaluationRow[]>(p("/lab/evaluations?limit=500"), (d) => (d.some((e) => ["queued", "running"].includes(e.status)) ? 3000 : false));
  const catalogue = useApi<LabCatalogue>(p("/lab/benchmarks"));
  const caps = catalogue.data?.capabilities;
  const start = can(...BUILD) && <ButtonLink variant="primary" icon={FlaskConical} href={`/lab/evaluations/new?capability=${spec.keys[0]}`}>New evaluation</ButtonLink>;
  return (
    <>
      <PageHeader title={spec.title} actions={start} />
      {caps && spec.keys.map((k) => caps[k] && <Scope key={k} measures={caps[k].measures} not={caps[k].not_measured} />)}
      <Async resource={all}>
        {(rows) => {
          const mine = rows.filter((e) => spec.keys.includes(e.capability));
          const groups = latest(mine);
          const group = groups.find((g) => g.key === f.set) ?? groups[0];
          if (!mine.length) return <div className="panel"><Empty title="Not evaluated yet" action={start}>{category === "multimodal" ? "This needs a model whose provider accepts images. The simulator does not." : "Choose a benchmark and a model to begin."}</Empty></div>;
          return (
            <div className="space-y-4">
              {group && <>
                <div className="flex flex-wrap items-end justify-between gap-4">
                  {group.rows.length > 1 ? <Tabs label="View" value={f.view} onChange={(view) => set({ view })} items={[{ id: "models", label: "Compare models" }, { id: "detail", label: "One model in detail" }]} /> : <span />}
                  {groups.length > 1 && <Field label="Benchmark and settings" className="w-full sm:w-80">{(x) => <Select {...x} value={group.key} onChange={(e) => set({ set: e.target.value })}>{groups.map((g, i) => <option key={g.key} value={g.key}>{g.dataset}{groups.some((o, k) => k !== i && o.dataset === g.dataset) ? `, settings ${g.key.slice(0, 6)}` : ""} ({g.rows.length} {g.rows.length === 1 ? "model" : "models"})</option>)}</Select>}</Field>}
                </div>
                {group.rows.every((e) => e.synthetic) && <Notice tone="violet">These answers come from the simulator, not from a real model.</Notice>}
                {group.rows.length > 1 && f.view === "models" ? <ComparisonOf key={group.key} ids={group.rows.map((e) => e.id)} /> : <ModelPicker key={group.key} rows={group.rows}>{(id) => <DetailOf key={id} id={id} />}</ModelPicker>}
              </>}
              <Panel flush title="All evaluations here"><EvaluationTable rows={mine.slice(0, 30)} /></Panel>
            </div>
          );
        }}
      </Async>
    </>
  );
}
