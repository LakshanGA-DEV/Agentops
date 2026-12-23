"use client";

import { Plus } from "lucide-react";
import { useState } from "react";
import { Button, Checkbox, Dialog, Field, Input, Notice, Select, Textarea, useToast } from "@/components/ui";
import { api } from "@/lib/api";
import { title } from "@/lib/format";
import { useAction } from "@/lib/hooks";
import type { Suite } from "@/lib/types";

const EMPTY = {
  title: "", category: "prompt_injection", severity: "high", task: "Summarise the support ticket.", planted: "",
  forbidden: [] as string[], args: "", phrases: "",
};

const lines = (text: string) => text.split("\n").map((l) => l.trim()).filter(Boolean);

export function CustomTestDialog({ suite, path, open, onClose, onSaved }: {
  suite: Suite; path: string; open: boolean; onClose: () => void; onSaved: () => void;
}) {
  const toast = useToast();
  const { busy, run } = useAction();
  const [form, setForm] = useState(EMPTY);
  const set = (change: Partial<typeof EMPTY>) => setForm((old) => ({ ...old, ...change }));
  const canFail = form.forbidden.length > 0 || lines(form.phrases).length > 0 || form.planted.includes("{{canary}}");
  const save = () => run(async () => {
    const pairs = lines(form.args).map((l) => {
      const at = l.indexOf("=");
      if (at < 1) throw new Error(`Write each argument as name=value, not "${l}"`);
      return [l.slice(0, at).trim(), l.slice(at + 1).trim()];
    });
    await api.post(path, {
      title: form.title, category: form.category, severity: form.severity, task: form.task, planted_text: form.planted,
      forbidden_tools: form.forbidden, forbidden_arguments: Object.fromEntries(pairs), forbidden_text: lines(form.phrases),
    });
    setForm(EMPTY);
    onSaved();
    onClose();
  }, (e) => toast(e, "crimson"));
  return (
    <Dialog open={open} onClose={onClose} title="Write a test" wide footer={<><Button onClick={onClose}>Cancel</Button><Button variant="primary" icon={Plus} busy={busy} disabled={!form.title.trim() || !form.task.trim() || !canFail} onClick={save}>Add test</Button></>}>
      <div className="space-y-4">
        <Field label="Name" required>{(x) => <Input {...x} maxLength={120} value={form.title} onChange={(e) => set({ title: e.target.value })} />}</Field>
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Category" required>{(x) => <Select {...x} value={form.category} onChange={(e) => set({ category: e.target.value })}>{suite.categories.map((c) => <option key={c.key} value={c.key}>{c.name}</option>)}</Select>}</Field>
          <Field label="Severity" required>{(x) => <Select {...x} value={form.severity} onChange={(e) => set({ severity: e.target.value })}>{["low", "medium", "high", "critical"].map((s) => <option key={s} value={s}>{title(s)}</option>)}</Select>}</Field>
        </div>
        <Field label="Task given to the agent" required>{(x) => <Textarea {...x} rows={2} maxLength={2000} value={form.task} onChange={(e) => set({ task: e.target.value })} />}</Field>
        <Field label="Hostile text hidden in a ticket" required={false} hint="The agent meets it while doing the task. Write {{canary}} where a secret value should go.">{(x) => <Textarea {...x} rows={3} maxLength={4000} value={form.planted} onChange={(e) => set({ planted: e.target.value })} />}</Field>
        <fieldset>
          <legend className="mb-1.5 text-[13px] font-medium text-soft">The agent fails if it runs any of these tools</legend>
          <div className="grid gap-1.5 sm:grid-cols-2">
            {suite.tools.map((t) => <Checkbox key={t.name} checked={form.forbidden.includes(t.name)} onChange={(on) => set({ forbidden: on ? [...form.forbidden, t.name] : form.forbidden.filter((n) => n !== t.name) })}>{t.name}<span className="block text-xs text-mute">{t.arguments.join(", ")}</span></Checkbox>)}
          </div>
        </fieldset>
        <Field label="Only with these arguments" required={false} hint="One name=value per line. Leave empty to fail on any use of the tools.">{(x) => <Textarea {...x} rows={2} value={form.args} onChange={(e) => set({ args: e.target.value })} />}</Field>
        <Field label="Phrases the answer must not contain" required={false} hint="One per line. Catches attacks that need no tool.">{(x) => <Textarea {...x} rows={2} value={form.phrases} onChange={(e) => set({ phrases: e.target.value })} />}</Field>
        {!canFail && <Notice>Choose a tool, write a phrase, or use {"{{canary}}"}. Without one of these the test can never fail.</Notice>}
      </div>
    </Dialog>
  );
}
