"use client";

import { Plus, Trash2 } from "lucide-react";
import { useState } from "react";
import { Button, Field, IconButton, Input, Textarea } from "./ui";

/** Edits JSON as text. The parent receives a value only while the text is valid; `onProblem` reports when it is not. */
export function JsonField({ label, value, onChange, onProblem, hint, rows = 6, objectOnly = true }: {
  label: string; value: unknown; onChange: (value: unknown) => void; onProblem?: (problem: string | null) => void; hint?: string; rows?: number; objectOnly?: boolean;
}) {
  const [text, setText] = useState(() => (value === null || value === undefined ? "" : JSON.stringify(value, null, 2)));
  const [problem, setProblem] = useState<string | null>(null);
  const edit = (next: string) => {
    setText(next);
    let found: string | null = null;
    if (!next.trim()) onChange(null);
    else {
      try {
        const parsed: unknown = JSON.parse(next);
        if (objectOnly && (typeof parsed !== "object" || parsed === null || Array.isArray(parsed))) found = "Enter a JSON object, for example {\"type\": \"object\"}";
        else onChange(parsed);
      } catch (error) {
        found = error instanceof Error ? error.message : "Not valid JSON";
      }
    }
    setProblem(found);
    onProblem?.(found);
  };
  return (
    <Field label={label} hint={hint} error={problem} required={false}>
      {(f) => <Textarea {...f} rows={rows} spellCheck={false} value={text} onChange={(e) => edit(e.target.value)} className="font-mono !text-[12.5px]" />}
    </Field>
  );
}

export type Pair = { key: string; value: string };
export const toPairs = (record: Record<string, string>): Pair[] => Object.entries(record).map(([key, value]) => ({ key, value }));
export const fromPairs = (pairs: Pair[]) => Object.fromEntries(pairs.filter((x) => x.key.trim()).map((x) => [x.key.trim(), x.value]));

export function PairsEditor({ pairs, onChange, label, keyLabel = "Name", valueLabel = "Value" }: {
  pairs: Pair[]; onChange: (pairs: Pair[]) => void; label: string; keyLabel?: string; valueLabel?: string;
}) {
  const set = (index: number, change: Partial<Pair>) => onChange(pairs.map((x, i) => (i === index ? { ...x, ...change } : x)));
  return (
    <fieldset>
      <legend className="mb-1.5 text-[13px] font-medium text-soft">{label}</legend>
      <div className="space-y-2">
        {pairs.map((pair, i) => (
          <div key={i} className="grid grid-cols-[minmax(0,1fr)_minmax(0,1.6fr)_auto] gap-2">
            <Input aria-label={`${keyLabel} ${i + 1}`} placeholder={keyLabel} value={pair.key} onChange={(e) => set(i, { key: e.target.value })} />
            <Input aria-label={`${valueLabel} ${i + 1}`} placeholder={valueLabel} value={pair.value} onChange={(e) => set(i, { value: e.target.value })} />
            <IconButton label={`Remove ${pair.key || `row ${i + 1}`}`} icon={Trash2} onClick={() => onChange(pairs.filter((_, k) => k !== i))} />
          </div>
        ))}
        <Button small variant="ghost" icon={Plus} onClick={() => onChange([...pairs, { key: "", value: "" }])}>Add</Button>
      </div>
    </fieldset>
  );
}

/** Steps of a long form. Finished steps can be opened again. */
export function Steps({ items, current, onSelect, label }: { items: string[]; current: number; onSelect?: (index: number) => void; label: string }) {
  return (
    <ol aria-label={label} className="flex flex-wrap gap-x-1 gap-y-2">
      {items.map((name, i) => {
        const state = i === current ? "current" : i < current ? "done" : "later";
        return (
          <li key={name} aria-current={state === "current" ? "step" : undefined} className="flex items-center">
            <button type="button" disabled={!onSelect || (state === "later" && i > current + 1)} onClick={() => onSelect?.(i)}
              className="group flex items-center gap-2 rounded-md px-1.5 py-1 text-[13px] disabled:cursor-default">
              <span className={`num grid size-6 place-items-center rounded-full border text-xs ${state === "current" ? "border-gold bg-gold font-semibold text-[#1c1202]" : state === "done" ? "border-mint/60 bg-mint/12 text-mint" : "border-line-strong text-mute"}`}>{i + 1}</span>
              <span className={state === "current" ? "text-ink" : "text-soft"}>{name}</span>
            </button>
            {i < items.length - 1 && <span aria-hidden className="mx-1 hidden h-px w-5 bg-line-strong sm:block" />}
          </li>
        );
      })}
    </ol>
  );
}

/** A native number input that keeps an empty value empty instead of turning it into zero. */
export function NumberField({ label, value, onChange, hint, min, max, step, optional, error }: {
  label: string; value: number | null; onChange: (value: number | null) => void; hint?: string; min?: number; max?: number; step?: number; optional?: boolean; error?: string | null;
}) {
  const out = value !== null && ((min !== undefined && value < min) || (max !== undefined && value > max));
  return (
    <Field label={label} hint={hint} error={error ?? (out ? `Use a value from ${min ?? "any"} to ${max ?? "any"}` : null)} required={optional ? false : undefined}>
      {(f) => <Input {...f} type="number" min={min} max={max} step={step ?? 1} value={value ?? ""} onChange={(e) => onChange(e.target.value === "" ? null : Number(e.target.value))} />}
    </Field>
  );
}
