"use client";

import { Archive, ArchiveRestore, Download, FileUp, FlaskConical, Pencil, Plus, Trash2 } from "lucide-react";
import { useParams, useRouter } from "next/navigation";
import { useState } from "react";
import { CaseDialog, ImportDialog, Problems } from "@/components/dataset-tools";
import { IntegrityPanel } from "@/components/lab-parts";
import { ProvenancePanel, Verdict } from "@/components/provenance";
import { PageHeader } from "@/components/shell";
import { Async, Badge, Button, ButtonLink, Confirm, Empty, Field, IconButton, Input, Notice, Pager, Panel, SearchBox, Select, SyntheticBadge, Table, Tabs, useToast } from "@/components/ui";
import { api, download, query } from "@/lib/api";
import { dateTime, integer, pretty } from "@/lib/format";
import { useAction, useApi, useQueryState, useUnsavedWarning } from "@/lib/hooks";
import { BUILD, LEAD, useSession } from "@/lib/session";
import type { DatasetDetail, TestCase } from "@/lib/types";

const LIMIT = 25;

export default function DatasetPage() {
  const { id } = useParams<{ id: string }>();
  const { p, project, can, role } = useSession();
  const router = useRouter();
  const toast = useToast();
  const { busy, run } = useAction();
  const [f, set] = useQueryState({ tab: "cases", version: "", q: "", offset: "0" });
  const [draft, setDraft] = useState<TestCase[] | null>(null);
  const [editing, setEditing] = useState<TestCase | "new" | null>(null);
  const [dialog, setDialog] = useState<"import" | "delete" | null>(null);
  const [note, setNote] = useState("");
  useUnsavedWarning(draft !== null);
  const dataset = useApi<DatasetDetail>(p(`/datasets/${id}` + query({ version_id: f.version })));
  const d = dataset.data;
  const current = d?.version?.id === d?.current_version_id;
  const build = can(...BUILD) && current;
  const cases = draft ?? d?.cases ?? [];
  const strip = (c: TestCase): TestCase => ({ key: c.key, input: c.input, variables: c.variables, expected: c.expected, criteria: c.criteria, category: c.category, tags: c.tags });
  const keep = (c: TestCase) => { const old = editing === "new" ? null : editing; setDraft(old ? cases.map((x) => (x.key === old.key ? c : x)) : [...cases, c]); setEditing(null); };
  const save = () => run(async () => { await api.post(p(`/datasets/${id}/versions`), { cases: cases.map(strip), note }); toast("Saved as a new version"); setDraft(null); setNote(""); set({ version: "" }); await dataset.reload(); }, (e) => toast(e, "crimson"));
  const get = (format: string) => void download(p(`/datasets/${id}/export` + query({ format, version_id: f.version })), `${d?.name}-v${d?.version?.number}.${format}`).catch((e: Error) => toast(e.message, "crimson"));
  const shown = cases.filter((c) => `${c.key} ${c.input} ${c.category} ${pretty(c.expected)} ${c.tags.join(" ")}`.toLowerCase().includes(f.q.toLowerCase()));
  const offset = Number(f.offset);
  return (
    <>
      <PageHeader back={{ href: "/datasets", label: "Datasets" }} title={<>{d?.name ?? "Dataset"}{!project.is_demo && d?.is_synthetic && <SyntheticBadge />}{d?.archived && <Badge>Archived</Badge>}</>} subtitle={d?.description}
        actions={d && <>
          <Select aria-label="Version" className="!w-auto" disabled={draft !== null} value={f.version || d.current_version_id} onChange={(e) => set({ version: e.target.value === d.current_version_id ? "" : e.target.value, offset: "0" })}>{d.versions.map((v) => <option key={v.id} value={v.id}>Version {v.number}{v.current ? " (current)" : ""}</option>)}</Select>
          {role !== "viewer" && <><Button variant="ghost" icon={Download} onClick={() => get("csv")}>CSV</Button><Button variant="ghost" icon={Download} onClick={() => get("jsonl")}>JSONL</Button></>}
          {build && <Button icon={FileUp} disabled={draft !== null} onClick={() => setDialog("import")}>Import</Button>}
          {can(...BUILD) && (d.kind === "model" ? <ButtonLink variant="primary" icon={FlaskConical} href={`/lab/evaluations/new?dataset=${id}`}>Evaluate a model</ButtonLink> : <ButtonLink variant="primary" icon={FlaskConical} href={`/benchmarks/new?dataset=${id}`}>Benchmark</ButtonLink>)}
        </>} />
      <Async resource={dataset}>
        {(data) => (
          <div className="space-y-4">
            {!current && <Notice tone="gold" title={`You are looking at version ${data.version?.number}`} action={<Button small onClick={() => set({ version: "" })}>Show current</Button>}>Old versions cannot be edited, so results that used them stay reproducible.</Notice>}
            {draft && <div className="panel sticky top-3 z-20 flex flex-wrap items-end gap-3 !border-gold/60 p-4"><p className="flex-1 text-sm">Unsaved changes: {draft.length} cases</p><Field label="What changed" required={false} className="min-w-56">{(x) => <Input {...x} value={note} maxLength={500} onChange={(e) => setNote(e.target.value)} />}</Field><Button onClick={() => setDraft(null)}>Discard</Button><Button variant="primary" busy={busy} onClick={save}>Save new version</Button></div>}
            <Tabs label="Dataset sections" value={f.tab} onChange={(tab) => set({ tab })} items={[{ id: "cases", label: "Test cases", count: cases.length }, { id: "quality", label: "Quality checks" }, { id: "versions", label: "Versions", count: data.versions.length }, { id: "manage", label: "Manage" }]} />
            {f.tab === "cases" && data.version?.provenance && <ProvenancePanel value={data.version.provenance} />}
            {f.tab === "cases" && (
              <Panel flush actions={<><SearchBox className="w-60" placeholder="Search cases" value={f.q} onChange={(q) => set({ q, offset: "0" })} />{build && <Button icon={Plus} onClick={() => setEditing("new")}>Add case</Button>}</>} title={`${integer(shown.length)} cases`}>
                <Table caption="Test cases" rows={shown.slice(offset, offset + LIMIT)} rowKey={(c) => c.key} empty={<Empty title={cases.length ? "No case matches" : "No test cases yet"} action={build && !cases.length && <><Button variant="primary" onClick={() => setEditing("new")}>Write one</Button><Button onClick={() => setDialog("import")}>Import a file</Button></>} />} columns={[
                  { key: "k", header: "Key", cell: (c) => <code className="text-[13px] whitespace-nowrap">{c.key}</code> }, { key: "i", header: "Input", cell: (c) => <span className="line-clamp-2 max-w-xl" title={c.input}>{c.input}</span> },
                  { key: "e", header: "Expected", hide: "sm", cell: (c) => <span className="line-clamp-2 max-w-xs text-soft">{pretty(c.expected) || (Object.keys(c.criteria).length ? "Checked by criteria" : "None")}</span> }, { key: "c", header: "Category", hide: "md", cell: (c) => <Badge>{c.category}</Badge> },
                  { key: "x", header: "Edit", cell: (c) => (build ? <span className="flex"><IconButton label={`Edit ${c.key}`} icon={Pencil} onClick={() => setEditing(c)} /><IconButton label={`Remove ${c.key}`} icon={Trash2} onClick={() => setDraft(cases.filter((x) => x.key !== c.key))} /></span> : null) },
                ]} />
                <Pager total={shown.length} limit={LIMIT} offset={offset} onChange={(o) => set({ offset: String(o) })} />
              </Panel>
            )}
            {f.tab === "quality" && <><Panel title="Format" note="Problems found while reading the cases">{data.problems.length ? <Problems problems={data.problems} /> : <p className="text-sm text-soft">No problems.</p>}</Panel><IntegrityPanel datasetId={id} versionId={f.version} /></>}
            {f.tab === "versions" && <Panel flush><Table caption="Dataset versions" rows={data.versions} rowKey={(v) => v.id} columns={[{ key: "n", header: "Version", cell: (v) => <span className="flex items-center gap-2 font-medium">{v.number}{v.current && <Badge tone="gold">Current</Badge>}{v.provenance && <Verdict value={v.provenance.verdict} />}</span> }, { key: "o", header: "Note", cell: (v) => <span className="text-soft">{v.note}</span> }, { key: "c", header: "Cases", align: "right", cell: (v) => v.case_count }, { key: "h", header: "Content hash", hide: "md", cell: (v) => <code className="text-xs">{v.content_hash.slice(0, 12)}</code> }, { key: "b", header: "Benchmarks", align: "right", hide: "sm", cell: (v) => v.benchmarks }, { key: "d", header: "Created", hide: "sm", cell: (v) => <span className="text-mute">{dateTime(v.created_at)}</span> }, { key: "x", header: "Open", cell: (v) => <Button small variant="ghost" onClick={() => set({ version: v.current ? "" : v.id, tab: "cases" })}>Show cases</Button> }]} /></Panel>}
            {f.tab === "manage" && <Panel title="Manage"><div className="divide-y divide-line"><div className="flex flex-wrap items-center justify-between gap-4 py-3"><p className="text-sm">{data.archived ? "Restore" : "Archive"}<span className="block text-[13px] text-mute">An archived dataset is hidden from new benchmarks. Its results stay.</span></p><Button icon={data.archived ? ArchiveRestore : Archive} busy={busy} disabled={!can(...BUILD)} onClick={() => void run(async () => { await api.patch(p(`/datasets/${id}`), { archived: !data.archived }); toast("Saved"); await dataset.reload(); }, (e) => toast(e, "crimson"))}>{data.archived ? "Restore" : "Archive"}</Button></div><div className="flex flex-wrap items-center justify-between gap-4 py-3"><p className="text-sm">Delete<span className="block text-[13px] text-mute">Only possible while no result depends on it.</span></p><Button variant="danger" disabled={!can(...LEAD)} onClick={() => setDialog("delete")}>Delete dataset</Button></div></div></Panel>}
          </div>
        )}
      </Async>
      {editing && <CaseDialog value={editing === "new" ? null : editing} taken={cases.map((c) => c.key)} onClose={() => setEditing(null)} onSave={keep} />}
      {dialog === "import" && <ImportDialog datasetId={id} onClose={() => setDialog(null)} onDone={() => { setDialog(null); void dataset.reload(); }} />}
      <Confirm open={dialog === "delete"} onClose={() => setDialog(null)} title="Delete this dataset?" action="Delete dataset" phrase={d?.name} onConfirm={async () => { await api.delete(p(`/datasets/${id}`)); toast("Dataset deleted"); router.push("/datasets"); }}><p>Every version is removed. This cannot be undone.</p></Confirm>
    </>
  );
}
