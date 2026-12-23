"use client";

import { useState } from "react";
import { api } from "@/lib/api";
import { useAction, useApi, useUnsavedWarning } from "@/lib/hooks";
import { useSession } from "@/lib/session";
import type { Integrations, Json, LabModel } from "@/lib/types";
import { JsonField, NumberField } from "./inputs";
import { Async, Button, ButtonLink, Checkbox, Field, Input, Notice, Panel, Select, Textarea, Toggle } from "./ui";

const RUNTIME = [["artifact", "Weights or image", "Repository and revision, or a file hash"], ["quantization", "Quantisation", "For example Q4_K_M or none"], ["engine", "Serving engine", "Name and version"], ["hardware", "GPU", ""], ["cpu", "CPU", ""], ["batch", "Batching", ""]] as const;

export function ModelForm({ model, onSaved }: { model?: LabModel; onSaved: (m: LabModel) => void }) {
  const { p } = useSession();
  const { busy, run } = useAction();
  const integrations = useApi<Integrations>(p("/integrations"));
  const start = { name: model?.name ?? "", provider: model?.provider ?? "synthetic", model: model?.model ?? "sim-comet", version_label: model?.version_label ?? "", deployment: model?.deployment ?? ("synthetic" as LabModel["deployment"]), credential_id: model?.credential_id ?? "", modalities: model?.modalities ?? (["text"] as LabModel["modalities"]), context_window: model?.context_window ?? null, context_source: model?.context_source ?? "", parameters: model?.parameters ?? {}, runtime: model?.runtime ?? {}, notes: model?.notes ?? "", active: model?.active ?? true };
  const [f, setF] = useState(start);
  const [error, setError] = useState<string | null>(null);
  const [broken, setBroken] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);
  useUnsavedWarning(!saved && JSON.stringify(f) !== JSON.stringify(start));
  const set = (n: Partial<typeof f>) => setF((x) => ({ ...x, ...n }));
  const save = () => run(async () => {
    const body = { ...f, credential_id: f.credential_id || null };
    const made = model ? await api.put<LabModel>(p(`/lab/models/${model.id}`), body) : await api.post<LabModel>(p("/lab/models"), body);
    setSaved(true);
    onSaved(made);
  }, setError);
  return (
    <Async resource={integrations}>
      {(d) => {
        const provider = d.providers.find((x) => x.id === f.provider);
        const needs = provider?.needs_key || provider?.needs_url;
        return (
          <form className="max-w-4xl space-y-4" onSubmit={(e) => { e.preventDefault(); void save(); }}>
            <Panel title="Which model">
              <div className="grid gap-5 sm:grid-cols-2">
                <Field label="Name" required hint="How it is shown here">{(x) => <Input {...x} required maxLength={120} value={f.name} onChange={(e) => set({ name: e.target.value })} />}</Field>
                <Field label="Provider">{(x) => <Select {...x} value={f.provider} onChange={(e) => set({ provider: e.target.value, credential_id: "", model: e.target.value === "synthetic" ? "sim-comet" : "", deployment: e.target.value === "synthetic" ? "synthetic" : e.target.value === "openai_compatible" ? "local" : "api" })}>{d.providers.map((v) => <option key={v.id} value={v.id}>{v.name}</option>)}</Select>}</Field>
                <Field label="Model ID" required hint="Exactly as the provider spells it. Prefer a dated version over an alias.">{(x) => <Input {...x} required maxLength={120} list="lab-models" value={f.model} onChange={(e) => set({ model: e.target.value })} />}</Field>
                <datalist id="lab-models">{f.provider === "synthetic" && ["sim-atlas", "sim-comet", "sim-ember"].map((m) => <option key={m} value={m} />)}</datalist>
                <Field label="Version label" required={false} hint="A release name or date you know it by">{(x) => <Input {...x} maxLength={120} value={f.version_label} onChange={(e) => set({ version_label: e.target.value })} />}</Field>
                {needs && <Field label="Connection" hint={provider!.credentials.length ? undefined : "Connect this provider first"}>{(x) => <Select {...x} value={f.credential_id} onChange={(e) => set({ credential_id: e.target.value })}><option value="">Use the first one</option>{provider!.credentials.map((c) => <option key={c.id} value={c.id}>{c.label}</option>)}</Select>}</Field>}
                {f.provider !== "synthetic" && <Field label="Runs on">{(x) => <Select {...x} value={f.deployment} onChange={(e) => set({ deployment: e.target.value as LabModel["deployment"] })}><option value="api">The provider&rsquo;s API</option><option value="local">My own hardware</option></Select>}</Field>}
              </div>
              {needs && !provider!.credentials.length && <div className="mt-4"><Notice tone="gold" action={<ButtonLink small href="/integrations">Connect</ButtonLink>}>There is no connection for {provider!.name} yet. You can register the model now, but not evaluate it.</Notice></div>}
            </Panel>
            <Panel title="What it accepts">
              <div className="space-y-5">
                <Checkbox checked={f.modalities.includes("image")} onChange={(v) => set({ modalities: v ? ["text", "image"] : ["text"] })}>It accepts images<span className="block text-[13px] text-mute">Tick this only if the provider says so. Audio, speech and video are not supported by any adapter here.</span></Checkbox>
                <div className="grid gap-5 sm:grid-cols-2"><NumberField label="Context window (tokens)" optional min={128} value={f.context_window} onChange={(v) => set({ context_window: v })} /><Field label="Where that figure comes from" required={!!f.context_window}>{(x) => <Input {...x} required={!!f.context_window} placeholder="Link to the model's page" value={f.context_source} onChange={(e) => set({ context_source: e.target.value })} />}</Field></div>
                <JsonField label="Extra request settings" value={Object.keys(f.parameters).length ? f.parameters : null} onChange={(v) => set({ parameters: (v ?? {}) as Json })} onProblem={setBroken} rows={3} hint="Sent with every request, for example a reasoning setting" />
              </div>
            </Panel>
            {f.deployment === "local" && <Panel title="Your hardware" note="Speed depends on these, so they are stored with every result."><div className="grid gap-5 sm:grid-cols-2">{RUNTIME.map(([k, label, hint]) => <Field key={k} label={label} hint={hint || undefined} required={false}>{(x) => <Input {...x} value={f.runtime[k] ?? ""} onChange={(e) => set({ runtime: { ...f.runtime, [k]: e.target.value } })} />}</Field>)}<NumberField label="GPU memory (GB)" optional min={0} step={0.5} value={f.runtime.gpu_memory_gb ?? null} onChange={(v) => set({ runtime: { ...f.runtime, gpu_memory_gb: v } })} /><NumberField label="Main memory (GB)" optional min={0} step={0.5} value={f.runtime.ram_gb ?? null} onChange={(v) => set({ runtime: { ...f.runtime, ram_gb: v } })} /></div></Panel>}
            <Panel><Field label="Notes" required={false}>{(x) => <Textarea {...x} rows={3} value={f.notes} onChange={(e) => set({ notes: e.target.value })} />}</Field>{model && <div className="mt-4"><Toggle label="Offer it for new evaluations" checked={f.active} onChange={(v) => set({ active: v })} /></div>}</Panel>
            {error && <Notice tone="crimson">{error}</Notice>}
            <div className="flex justify-end gap-2"><ButtonLink variant="ghost" href={model ? `/lab/models/${model.id}` : "/lab/models"}>Cancel</ButtonLink><Button type="submit" variant="primary" busy={busy} disabled={!f.name.trim() || !f.model.trim() || !!broken}>{model ? "Save" : "Register model"}</Button></div>
          </form>
        );
      }}
    </Async>
  );
}
