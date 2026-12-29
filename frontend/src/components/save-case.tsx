"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { Button, Code, Dialog, Field, Input, Notice, Select, Textarea } from "@/components/ui";
import { api } from "@/lib/api";
import { pretty } from "@/lib/format";
import { useAction, useApi } from "@/lib/hooks";
import { useSession } from "@/lib/session";
import type { RunDetail } from "@/lib/types";

/** Text stays text. A number or JSON is stored as such, because it is compared by value. */
function parse(text: string): unknown {
  const t = text.trim();
  if (!t) return null;
  if (/^-?\d+(\.\d+)?$/.test(t) || /^[[{]/.test(t)) { try { return JSON.parse(t); } catch { return t; } }
  return t;
}

export function SaveCaseDialog({ run, onClose }: { run: RunDetail; onClose: () => void }) {
  const { p } = useSession();
  const router = useRouter();
  const { busy, run: act } = useAction();
  const datasets = useApi<{ items: { id: string; name: string; archived?: boolean }[] }>(p("/datasets"));
  const [dataset, setDataset] = useState("");
  const [expected, setExpected] = useState(run.outcome === "fail" || run.output === null ? "" : pretty(run.output));
  const [category, setCategory] = useState(run.category || "general");
  const [error, setError] = useState<string | null>(null);
  const save = () => act(async () => { await api.post(p(`/runs/${run.id}/test-case`), { dataset_id: dataset, expected: parse(expected), category }); router.push(`/datasets/${dataset}`); }, setError);
  return (
    <Dialog open onClose={onClose} title="Save as test case" footer={<><Button onClick={onClose}>Cancel</Button><Button variant="primary" busy={busy} disabled={!dataset || !category.trim()} onClick={save}>Save</Button></>}>
      <div className="space-y-4">
        <p className="text-sm text-soft">The task of this run is added to a dataset as a new version. Benchmarks then check it every time.</p>
        <Field label="Dataset" required>{(f) => <Select {...f} value={dataset} onChange={(e) => setDataset(e.target.value)}><option value="">Choose</option>{datasets.data?.items.filter((d) => !d.archived).map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}</Select>}</Field>
        <Code title="Task" text={pretty(run.input)} max="8rem" />
        <Field label="The right answer" required={false} hint={run.outcome === "fail" ? "This run did not pass, so its answer is not filled in" : "Check it. Benchmarks treat it as the truth"}>{(f) => <Textarea {...f} rows={3} value={expected} onChange={(e) => setExpected(e.target.value)} />}</Field>
        <Field label="Category" required>{(f) => <Input {...f} maxLength={80} value={category} onChange={(e) => setCategory(e.target.value)} />}</Field>
        {error && <Notice tone="crimson">{error}</Notice>}
      </div>
    </Dialog>
  );
}
