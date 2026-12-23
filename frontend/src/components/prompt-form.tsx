"use client";

import { Play } from "lucide-react";
import { useMemo, useState } from "react";
import { api } from "@/lib/api";
import { integer, money } from "@/lib/format";
import { useAction, useApi } from "@/lib/hooks";
import { useSession } from "@/lib/session";
import type { Integrations } from "@/lib/types";
import { Badge, Button, Code, Field, Input, Notice, Panel, Select, SyntheticBadge, Textarea } from "./ui";

export interface PromptDraft { template: string; variables: Record<string, string>; model_hint: string; note: string }
interface Tested { rendered: string; output: string; model: string; synthetic: boolean; input_tokens: number | null; output_tokens: number | null; cost_usd: number | null }
export const placeholders = (template: string) => [...new Set([...template.matchAll(/\{\{\s*([A-Za-z_]\w*)\s*\}\}/g)].map((m) => m[1]!))];

export function PromptEditor({ value, onChange, children }: { value: PromptDraft; onChange: (v: PromptDraft) => void; children?: React.ReactNode }) {
  const { p } = useSession();
  const { busy, run } = useAction();
  const names = useMemo(() => placeholders(value.template), [value.template]);
  const integrations = useApi<Integrations>(p("/integrations"));
  const [input, setInput] = useState("Where is my order?");
  const [provider, setProvider] = useState("synthetic");
  const [model, setModel] = useState("sim-comet");
  const [result, setResult] = useState<Tested | null>(null);
  const [error, setError] = useState<string | null>(null);
  const test = () => run(async () => { setError(null); setResult(await api.post<Tested>(p("/prompts/test"), { template: value.template, variables: Object.fromEntries(names.map((n) => [n, value.variables[n] ?? ""])), input, provider, model })); }, (e) => { setResult(null); setError(e); });
  return (
    <div className="grid items-start gap-4 xl:grid-cols-[minmax(0,1.3fr)_minmax(0,1fr)]">
      <Panel title="Prompt" note="Write {{name}} where a value should go.">
        <div className="space-y-5">
          <Field label="Template" required>{(f) => <Textarea {...f} rows={12} maxLength={50000} spellCheck={false} className="font-mono !text-[13px]" value={value.template} onChange={(e) => onChange({ ...value, template: e.target.value })} />}</Field>
          {names.length > 0 && <fieldset><legend className="mb-2 text-[13px] font-medium text-soft">Values</legend><div className="grid gap-3 sm:grid-cols-2">{names.map((n) => <Field key={n} label={n}>{(f) => <Input {...f} value={value.variables[n] ?? ""} onChange={(e) => onChange({ ...value, variables: { ...value.variables, [n]: e.target.value } })} />}</Field>)}</div></fieldset>}
          <div className="grid gap-4 sm:grid-cols-2"><Field label="Written for" hint="The model you had in mind" required={false}>{(f) => <Input {...f} value={value.model_hint} onChange={(e) => onChange({ ...value, model_hint: e.target.value })} />}</Field><Field label="What changed" required={false}>{(f) => <Input {...f} value={value.note} onChange={(e) => onChange({ ...value, note: e.target.value })} />}</Field></div>
          {children}
        </div>
      </Panel>
      <Panel title="Try it" note="One message, without tools. Nothing is stored." className="xl:sticky xl:top-5">
        <div className="space-y-4">
          <div className="grid grid-cols-2 gap-3"><Field label="Provider">{(f) => <Select {...f} value={provider} onChange={(e) => { setProvider(e.target.value); setModel(e.target.value === "synthetic" ? "sim-comet" : ""); }}>{integrations.data?.providers.filter((x) => x.id === "synthetic" || x.credentials.length).map((x) => <option key={x.id} value={x.id}>{x.name}</option>) ?? <option value="synthetic">Synthetic</option>}</Select>}</Field><Field label="Model">{(f) => <Input {...f} value={model} onChange={(e) => setModel(e.target.value)} />}</Field></div>
          <Field label="Message">{(f) => <Textarea {...f} rows={2} value={input} onChange={(e) => setInput(e.target.value)} />}</Field>
          <Button icon={Play} busy={busy} disabled={!value.template.trim() || !input.trim() || !model} onClick={test}>Send</Button>
          {error && <Notice tone="crimson">{error}</Notice>}
          {result && <><p className="flex flex-wrap items-center gap-2 text-[13px] text-mute"><Badge>{result.model}</Badge>{result.synthetic && <SyntheticBadge />}{integer(result.input_tokens)} in, {integer(result.output_tokens)} out, {money(result.cost_usd)}</p><Code title="Reply" text={result.output} max="12rem" /><Code title="Prompt with values" text={result.rendered} max="12rem" /></>}
        </div>
      </Panel>
    </div>
  );
}
