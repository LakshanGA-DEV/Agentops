"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { PromptEditor, type PromptDraft } from "@/components/prompt-form";
import { PageHeader } from "@/components/shell";
import { Button, ButtonLink, Field, Input, Notice, Panel } from "@/components/ui";
import { api } from "@/lib/api";
import { useAction, useUnsavedWarning } from "@/lib/hooks";
import { useSession } from "@/lib/session";

export default function NewPromptPage() {
  const { p } = useSession();
  const router = useRouter();
  const { busy, run } = useAction();
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [draft, setDraft] = useState<PromptDraft>({ template: "You are a support agent for {{company}}.\nUse the tools to find facts before you answer.", variables: { company: "Northwind" }, model_hint: "", note: "First draft" });
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);
  useUnsavedWarning(Boolean(name) && !saved);
  const save = () => run(async () => { const made = await api.post<{ id: string }>(p("/prompts"), { name, description, ...draft }); setSaved(true); router.push(`/prompts/${made.id}`); }, setError);
  return (
    <>
      <PageHeader back={{ href: "/prompts", label: "Prompts" }} title="New prompt" />
      <div className="space-y-4">
        <Panel><div className="grid gap-5 sm:grid-cols-2"><Field label="Name" required>{(f) => <Input {...f} autoFocus maxLength={120} value={name} onChange={(e) => setName(e.target.value)} />}</Field><Field label="Description" required={false}>{(f) => <Input {...f} value={description} onChange={(e) => setDescription(e.target.value)} />}</Field></div></Panel>
        <PromptEditor value={draft} onChange={setDraft}>{error && <Notice tone="crimson">{error}</Notice>}<div className="flex justify-end gap-2"><ButtonLink variant="ghost" href="/prompts">Cancel</ButtonLink><Button variant="primary" busy={busy} disabled={!name.trim() || !draft.template.trim()} onClick={save}>Save prompt</Button></div></PromptEditor>
      </div>
    </>
  );
}
