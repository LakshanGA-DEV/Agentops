"use client";

import { FlaskConical, Plus } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { PageHeader } from "@/components/shell";
import { Async, Button, Dialog, Empty, Field, Input, Notice, Panel, Status, Table, Textarea } from "@/components/ui";
import { api } from "@/lib/api";
import { dateOnly, integer } from "@/lib/format";
import { useAction, useApi } from "@/lib/hooks";
import { LEAD, useSession } from "@/lib/session";
import type { ExperimentRow } from "@/lib/types";

export default function ExperimentsPage() {
  const { p, can } = useSession();
  const router = useRouter();
  const { busy, run } = useAction();
  const [open, setOpen] = useState(false);
  const [form, setForm] = useState({ title: "", research_question: "", hypothesis: "" });
  const [error, setError] = useState<string | null>(null);
  const list = useApi<ExperimentRow[]>(p("/experiments"));
  const write = can(...LEAD, "researcher");
  const create = () => run(async () => { const e = await api.post<{ id: string }>(p("/experiments"), form); router.push(`/experiments/${e.id}`); }, setError);
  const add = write && <Button variant="primary" icon={Plus} onClick={() => setOpen(true)}>New experiment</Button>;
  return (
    <>
      <PageHeader title="Experiments" subtitle="A question, a plan, and the results that answer it" actions={add} />
      <Async resource={list}>
        {(rows) => (
          <Panel flush>
            <Table caption="Experiments" rows={rows} rowKey={(e) => e.id} href={(e) => `/experiments/${e.id}`} empty={<Empty icon={FlaskConical} title="No experiments yet" action={add}>Write the question and your expectation before you look at results.</Empty>} columns={[
              { key: "t", header: "Experiment", cell: (e) => <span><span className="block font-medium"><span className="num text-mute">{e.code}</span> {e.title}</span><span className="block max-w-2xl truncate text-[13px] text-mute">{e.research_question}</span></span> },
              { key: "s", header: "State", cell: (e) => <Status value={e.running ? "running" : e.status} /> }, { key: "b", header: "Benchmarks", align: "right", cell: (e) => e.benchmarks }, { key: "r", header: "Runs", align: "right", hide: "sm", cell: (e) => integer(e.runs) }, { key: "d", header: "Created", hide: "md", cell: (e) => <span className="text-mute">{dateOnly(e.created_at)}</span> },
            ]} />
          </Panel>
        )}
      </Async>
      <Dialog open={open} onClose={() => setOpen(false)} title="New experiment" footer={<><Button onClick={() => setOpen(false)}>Cancel</Button><Button variant="primary" busy={busy} disabled={!form.title.trim()} onClick={create}>Create</Button></>}>
        <div className="space-y-4">
          <Field label="Title" required>{(f) => <Input {...f} autoFocus maxLength={200} value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} />}</Field>
          <Field label="Question" hint="Something the data could answer">{(f) => <Textarea {...f} rows={2} value={form.research_question} onChange={(e) => setForm({ ...form, research_question: e.target.value })} />}</Field>
          <Field label="What you expect" hint="Written now, it cannot be fitted to the results later">{(f) => <Textarea {...f} rows={2} value={form.hypothesis} onChange={(e) => setForm({ ...form, hypothesis: e.target.value })} />}</Field>
          {error && <Notice tone="crimson">{error}</Notice>}
        </div>
      </Dialog>
    </>
  );
}
