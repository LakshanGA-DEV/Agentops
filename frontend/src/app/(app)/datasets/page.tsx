"use client";

import { Database, FileUp, Plus } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { ImportDialog } from "@/components/dataset-tools";
import { PageHeader } from "@/components/shell";
import { Async, Badge, Button, Dialog, Empty, Field, Input, Notice, Panel, SearchBox, SyntheticBadge, Table, Tabs, Textarea, useToast } from "@/components/ui";
import { api } from "@/lib/api";
import { ago, integer } from "@/lib/format";
import { useAction, useApi, useQueryState } from "@/lib/hooks";
import { BUILD, useSession } from "@/lib/session";
import type { DatasetRow } from "@/lib/types";

interface List { items: DatasetRow[]; builtin: { key: string; name: string; description: string; installed: boolean }[] }

export default function DatasetsPage() {
  const { p, can } = useSession();
  const router = useRouter();
  const toast = useToast();
  const { busy, run } = useAction();
  const [f, set] = useQueryState({ q: "", tab: "active" });
  const [open, setOpen] = useState<"new" | "import" | null>(null);
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [error, setError] = useState<string | null>(null);
  const list = useApi<List>(p("/datasets"));
  const build = can(...BUILD);
  const create = () => run(async () => { const d = await api.post<{ id: string }>(p("/datasets"), { name, description }); router.push(`/datasets/${d.id}`); }, setError);
  const install = (key: string) => run(async () => { await api.post(p(`/datasets/builtin/${key}`)); toast("Added"); await list.reload(); }, (e) => toast(e, "crimson"));
  return (
    <>
      <PageHeader title="Datasets" subtitle="Test cases with versions that never change" actions={build && <><Button icon={FileUp} onClick={() => setOpen("import")}>Import file</Button><Button variant="primary" icon={Plus} onClick={() => setOpen("new")}>New dataset</Button></>} />
      <Async resource={list}>
        {(d) => {
          const agents = d.items.filter((x) => !x.archived && x.kind !== "model");
          const models = d.items.filter((x) => !x.archived && x.kind === "model");
          const old = d.items.filter((x) => x.archived);
          const rows = (f.tab === "archived" ? old : f.tab === "models" ? models : agents).filter((x) => `${x.name} ${x.description}`.toLowerCase().includes(f.q.toLowerCase()));
          const missing = d.builtin.filter((b) => !b.installed);
          return (
            <div className="space-y-4">
              <div className="flex flex-wrap items-center gap-3"><Tabs label="Dataset kind" value={f.tab} onChange={(tab) => set({ tab })} items={[{ id: "active", label: "For agents", count: agents.length }, { id: "models", label: "For models", count: models.length }, { id: "archived", label: "Archived", count: old.length }]} /><SearchBox className="min-w-52 flex-1 sm:max-w-xs" placeholder="Search datasets" value={f.q} onChange={(q) => set({ q })} /></div>
              <Panel flush>
                <Table caption="Datasets" rows={rows} rowKey={(x) => x.id} href={(x) => `/datasets/${x.id}`} empty={<Empty icon={Database} title={d.items.length ? "No dataset matches" : "No datasets yet"}>{!d.items.length && "Add one of the built-in sets below, import a file, or write your own cases."}</Empty>} columns={[
                  { key: "n", header: "Dataset", cell: (x) => <span><span className="flex items-center gap-2 font-medium">{x.name}{x.is_synthetic && <SyntheticBadge />}</span><span className="block max-w-lg truncate text-[13px] text-mute">{x.description}</span></span> },
                  { key: "c", header: "Cases", align: "right", cell: (x) => integer(x.case_count) }, { key: "v", header: "Version", align: "right", cell: (x) => x.version }, { key: "u", header: "Changed", hide: "sm", cell: (x) => <span className="text-mute">{ago(x.updated_at)}</span> }, { key: "a", header: "State", hide: "lg", cell: (x) => (x.archived ? <Badge>Archived</Badge> : null) },
                ]} />
              </Panel>
              {build && f.tab === "active" && missing.length > 0 && <Panel title="Built-in datasets" note="Made up for this project. Good for trying things out."><ul className="grid gap-3 md:grid-cols-3">{missing.map((b) => <li key={b.key} className="flex flex-col rounded-lg border border-line p-4"><span className="font-medium">{b.name}</span><span className="mt-1 flex-1 text-[13px] text-soft">{b.description}</span><Button small className="mt-3 self-start" busy={busy} onClick={() => install(b.key)}>Add</Button></li>)}</ul></Panel>}
            </div>
          );
        }}
      </Async>
      {open === "import" && <ImportDialog onClose={() => setOpen(null)} onDone={(id) => router.push(`/datasets/${id}`)} />}
      <Dialog open={open === "new"} onClose={() => setOpen(null)} title="New dataset" footer={<><Button onClick={() => setOpen(null)}>Cancel</Button><Button variant="primary" busy={busy} disabled={!name.trim()} onClick={create}>Create</Button></>}>
        <div className="space-y-4"><Field label="Name" required>{(x) => <Input {...x} autoFocus maxLength={120} value={name} onChange={(e) => setName(e.target.value)} />}</Field><Field label="Description" required={false}>{(x) => <Textarea {...x} rows={2} value={description} onChange={(e) => setDescription(e.target.value)} />}</Field>{error && <Notice tone="crimson">{error}</Notice>}</div>
      </Dialog>
    </>
  );
}
