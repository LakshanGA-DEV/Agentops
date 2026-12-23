"use client";

import { title } from "@/lib/format";
import type { Json } from "@/lib/types";
import { JsonField, NumberField } from "./inputs";
import { Field, Input, Select, Textarea, Toggle } from "./ui";

interface Schema {
  type?: string; enum?: string[]; const?: string; anyOf?: Schema[]; default?: unknown; title?: string; description?: string; minimum?: number; maximum?: number;
  properties?: Record<string, Schema>; $ref?: string; $defs?: Record<string, Schema>; allOf?: Schema[];
}
const LONG = new Set(["code", "rubric", "custom_criterion", "pattern"]);
const LABELS: Record<string, string> = { code: "Python code", numeric_tolerance: "Allowed numeric difference", credential_id: "Credential ID", timeout_s: "Time limit (s)", max_tokens: "Output token limit", custom_criterion: "Your own criterion" };
const HINTS: Record<string, string> = {
  code: "Define evaluate(context) and return a score from 0 to 1. context has input, output, expected, criteria and tool_calls.",
  custom_criterion: "Replaces the dimension when filled in.", rubric: "Describe what each score means.", schema: "Leave empty to use the schema stored on each test case.",
  pattern: "Leave empty to use the pattern stored on each test case.",
};

const nullable = (s: Schema) => s.anyOf?.some((x) => x.type === "null") ?? false;
function resolve(s: Schema, root: Schema): Schema {
  const base = s.anyOf?.find((x) => x.type !== "null") ?? s.allOf?.[0] ?? s;
  return base.$ref ? { ...root.$defs?.[base.$ref.split("/").pop() ?? ""], ...s, $ref: undefined } : { ...s, ...base };
}

/** The settings of an evaluator, drawn from the schema its server-side class publishes. Plugins get a form for free. */
export function SchemaForm({ schema, value, onChange, choices = {}, onProblem }: {
  schema: Json; value: Json; onChange: (value: Json) => void; choices?: Record<string, { value: string; label: string }[]>; onProblem: (key: string, text: string | null) => void;
}) {
  const root = schema as Schema;
  const set = (key: string, next: unknown) => onChange({ ...value, [key]: next });
  const entries = Object.entries(root.properties ?? {});
  if (!entries.length) return <p className="text-sm text-soft">This evaluator has no settings. It reads what it needs from each test case.</p>;
  return (
    <div className="grid gap-5 lg:grid-cols-2">
      {entries.map(([key, raw]) => {
        const s = resolve(raw, root);
        const label = LABELS[key] ?? title(key);
        const hint = HINTS[key] ?? s.description;
        const now = value[key] ?? s.default ?? null;
        const options = choices[key] ?? s.enum?.map((x) => ({ value: x, label: title(x) }));
        if (options) return <Field key={key} label={label} hint={hint}>{(f) => <Select {...f} value={String(now ?? "")} onChange={(e) => set(key, e.target.value)}>{nullable(raw) && <option value="">None</option>}{options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}</Select>}</Field>;
        if (s.type === "boolean") return <Toggle key={key} label={label} hint={hint} checked={Boolean(now)} onChange={(v) => set(key, v)} />;
        if (s.type === "number" || s.type === "integer") return <NumberField key={key} label={label} hint={hint} optional={nullable(raw) || undefined} min={s.minimum} max={s.maximum} step={s.type === "integer" ? 1 : 0.01} value={now as number | null} onChange={(v) => set(key, v)} />;
        if (s.type === "string") {
          return LONG.has(key)
            ? <Field key={key} label={label} hint={hint} className="lg:col-span-2">{(f) => <Textarea {...f} rows={key === "code" ? 12 : 3} spellCheck={key !== "code"} className={key === "code" || key === "pattern" ? "font-mono !text-[12.5px]" : ""} value={String(now ?? "")} onChange={(e) => set(key, e.target.value)} />}</Field>
            : <Field key={key} label={label} hint={hint}>{(f) => <Input {...f} value={String(now ?? "")} onChange={(e) => set(key, e.target.value === "" && nullable(raw) ? null : e.target.value)} />}</Field>;
        }
        return <div key={key} className="lg:col-span-2"><JsonField label={label} hint={hint} value={now} objectOnly={s.type === "object"} onChange={(v) => set(key, v)} onProblem={(t) => onProblem(key, t)} /></div>;
      })}
    </div>
  );
}
