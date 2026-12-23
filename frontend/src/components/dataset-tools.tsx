"use client";

import { FileUp } from "lucide-react";
import { useState } from "react";
import { api } from "@/lib/api";
import { pretty } from "@/lib/format";
import { useAction } from "@/lib/hooks";
import { useSession } from "@/lib/session";
import type { Json, Problem, TestCase } from "@/lib/types";
import { JsonField } from "./inputs";
import { Badge, Button, Checkbox, Dialog, Field, Input, Notice, Textarea, useToast } from "./ui";

const MAX_BYTES = 8_000_000;
interface Checked { ok: boolean; rows: number; problems: Problem[]; problem_count: number; preview: TestCase[] }

export function Problems({ problems }: { problems: Problem[] }) {
  return (
    <ul className="max-h-52 space-y-1.5 overflow-y-auto rounded-md border border-line p-3 text-[13px]">
      {problems.map((x, i) => <li key={i} className="flex gap-2"><Badge tone={x.level === "error" ? "crimson" : "gold"}>{x.level === "error" ? "Error" : "Warning"}</Badge><span className="text-soft">{x.row > 0 && `Row ${x.row}`}{x.field && `, ${x.field}`}: {x.message}</span></li>)}
    </ul>
  );
}

/** Checks a CSV or JSONL file on the server and shows every problem before anything is stored. */
export function ImportDialog({ datasetId, onClose, onDone }: { datasetId?: string; onClose: () => void; onDone: (id: string) => void }) {
  const { p } = useSession();
  const toast = useToast();
  const { busy, run } = useAction();
  const [file, setFile] = useState<{ name: string; content: string } | null>(null);
  const [name, setName] = useState("");
  const [append, setAppend] = useState(false);
  const [checked, setChecked] = useState<Checked | null>(null);
  const [error, setError] = useState<string | null>(null);
  const read = (chosen: File | undefined) => run(async () => {
    setChecked(null);
    setError(null);
    if (!chosen) return;
    if (chosen.size > MAX_BYTES) throw new Error("The file is larger than 8 MB. Split it into parts.");
    const content = await chosen.text();
    setFile({ name: chosen.name, content });
    const stem = (n: string) => n.replace(/\.[^.]+$/, "");
    if (!name || (file && name === stem(file.name))) setName(stem(chosen.name)); // a name that was typed is kept
    setChecked(await api.post<Checked>(p("/datasets/validate"), { filename: chosen.name, content }));
  }, setError);
  const save = () => run(async () => {
    const id = datasetId ?? (await api.post<{ id: string }>(p("/datasets"), { name })).id;
    try {
      await api.post(p(`/datasets/${id}/import`), { filename: file!.name, content: file!.content, append });
    } catch (problem) {
      if (!datasetId) await api.delete(p(`/datasets/${id}`)).catch(() => undefined); // do not leave an empty dataset behind
      throw problem;
    }
    toast("Imported");
    onDone(id);
  }, setError);
  return (
    <Dialog open wide onClose={onClose} title={datasetId ? "Import test cases" : "Import a dataset"} footer={<><Button onClick={onClose}>Cancel</Button><Button variant="primary" busy={busy} disabled={!checked?.ok || (!datasetId && !name.trim())} onClick={save}>Import {checked?.ok ? `${checked.rows} cases` : ""}</Button></>}>
      <div className="space-y-4">
        <Field label="File" hint="CSV with an input column, or JSON Lines. Other columns: key, expected, category, tags, criteria, variables.">{(f) => <input {...f} type="file" disabled={busy} accept=".csv,.jsonl" onChange={(e) => void read(e.target.files?.[0])} className="field file:mr-3 file:rounded-sm file:border-0 file:bg-raised file:px-3 file:py-1 file:text-ink" />}</Field>
        {!datasetId && file && <Field label="Name" required>{(f) => <Input {...f} maxLength={120} value={name} onChange={(e) => setName(e.target.value)} />}</Field>}
        {datasetId && <Checkbox checked={append} onChange={setAppend}>Add to the current cases instead of replacing them</Checkbox>}
        {error && <Notice tone="crimson">{error}</Notice>}
        {checked && <>
          <Notice tone={checked.ok ? "mint" : "crimson"} title={checked.ok ? `${checked.rows} rows can be imported` : "This file cannot be imported yet"}>{checked.problem_count ? `${checked.problem_count} things to look at.` : "No problems found."}</Notice>
          {checked.problems.length > 0 && <Problems problems={checked.problems} />}
          {checked.preview.length > 0 && <div><h3 className="mb-2 text-[13px] font-medium text-soft">First rows</h3><ul className="space-y-2">{checked.preview.slice(0, 3).map((c) => <li key={c.key} className="rounded-md border border-line px-3 py-2 text-[13px]"><code className="text-mute">{c.key}</code> <span>{c.input.slice(0, 200)}</span>{c.expected !== null && <span className="block text-mint">{pretty(c.expected).slice(0, 160)}</span>}</li>)}</ul></div>}
        </>}
        {!file && <p className="flex items-center gap-2 text-[13px] text-mute"><FileUp className="size-4" aria-hidden />Nothing is stored until you press Import.</p>}
      </div>
    </Dialog>
  );
}

export function CaseDialog({ value, taken, onClose, onSave }: { value: TestCase | null; taken: string[]; onClose: () => void; onSave: (c: TestCase) => void }) {
  const [c, setC] = useState<TestCase>(() => value ?? { key: "", input: "", variables: {}, expected: null, criteria: {}, category: "general", tags: [] });
  const [expected, setExpected] = useState(() => (value?.expected === null || value?.expected === undefined ? "" : typeof value.expected === "string" ? value.expected : JSON.stringify(value.expected)));
  const [broken, setBroken] = useState<Record<string, string | null>>({});
  const clash = taken.includes(c.key.trim()) && c.key.trim() !== value?.key;
  const save = () => {
    let answer: unknown = expected === "" ? null : expected;
    // Numbers, lists and objects are stored as such, so that they can be compared by value.
    if (/^\s*([[{]|-?\d+(\.\d+)?\s*$|true$|false$)/.test(expected)) try { answer = JSON.parse(expected); } catch { /* keep the text */ }
    onSave({ ...c, key: c.key.trim(), expected: answer });
  };
  return (
    <Dialog open wide onClose={onClose} title={value ? "Edit test case" : "Add a test case"} footer={<><Button onClick={onClose}>Cancel</Button><Button variant="primary" disabled={!c.key.trim() || !c.input.trim() || clash || Object.values(broken).some(Boolean)} onClick={save}>Keep change</Button></>}>
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Key" required error={clash ? "Another case has this key" : null}>{(f) => <Input {...f} maxLength={80} value={c.key} onChange={(e) => setC({ ...c, key: e.target.value })} />}</Field>
        <Field label="Category">{(f) => <Input {...f} maxLength={80} value={c.category} onChange={(e) => setC({ ...c, category: e.target.value })} />}</Field>
        <Field label="Input" required className="sm:col-span-2">{(f) => <Textarea {...f} rows={4} value={c.input} onChange={(e) => setC({ ...c, input: e.target.value })} />}</Field>
        <Field label="Expected answer" required={false} className="sm:col-span-2" hint="Text, a number, or JSON">{(f) => <Textarea {...f} rows={2} value={expected} onChange={(e) => setExpected(e.target.value)} />}</Field>
        <Field label="Tags" required={false} hint="Separate with commas" className="sm:col-span-2">{(f) => <Input {...f} defaultValue={c.tags.join(", ")} onChange={(e) => setC({ ...c, tags: e.target.value.split(",").map((t) => t.trim()).filter(Boolean) })} />}</Field>
        <JsonField label="Criteria" value={Object.keys(c.criteria).length ? c.criteria : null} onChange={(v) => setC({ ...c, criteria: (v ?? {}) as Json })} onProblem={(t) => setBroken((b) => ({ ...b, criteria: t }))} hint='For agents: tools, required_fields, json_schema, regex, assertions. For models: scoring, for example {"scoring": {"method": "number"}}' />
        <JsonField label="Variables" value={Object.keys(c.variables).length ? c.variables : null} onChange={(v) => setC({ ...c, variables: (v ?? {}) as Json })} onProblem={(t) => setBroken((b) => ({ ...b, variables: t }))} />
      </div>
    </Dialog>
  );
}
