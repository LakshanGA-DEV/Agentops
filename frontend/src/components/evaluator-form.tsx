"use client";

import { FlaskConical } from "lucide-react";
import { useRouter } from "next/navigation";
import { useMemo, useState } from "react";
import { api, query } from "@/lib/api";
import { pretty } from "@/lib/format";
import { useAction, useApi, useUnsavedWarning } from "@/lib/hooks";
import { LEAD, useSession } from "@/lib/session";
import type { EvaluatorDetail, EvaluatorType, Json, RunRow } from "@/lib/types";
import { JsonField } from "./inputs";
import { SchemaForm } from "./schema-form";
import { Async, Button, ButtonLink, Code, cx, Fact, Field, Input, Nature, Notice, Panel, Select, Status, Tabs, Textarea, useToast } from "./ui";

interface Types { items: EvaluatorType[]; dimensions: Record<string, string> }
interface TestResult { nature: string; status: string; score: number | null; passed: boolean | null; threshold: number; explanation: string; evidence: unknown; judge_model: string }

function defaults(schema: Json): Json {
  return Object.fromEntries(Object.entries((schema as { properties?: Record<string, { default?: unknown }> }).properties ?? {}).filter(([, s]) => s.default !== undefined).map(([k, s]) => [k, s.default]));
}

export function EvaluatorForm({ evaluator }: { evaluator?: EvaluatorDetail }) {
  const { p } = useSession();
  const types = useApi<Types>(p("/evaluator-types"));
  return <Async resource={types}>{(data) => <Builder data={data} evaluator={evaluator} />}</Async>;
}

function Builder({ data, evaluator }: { data: Types; evaluator?: EvaluatorDetail }) {
  const { p, can } = useSession();
  const router = useRouter();
  const toast = useToast();
  const { busy, run } = useAction();
  const current = evaluator?.versions.find((v) => v.current) ?? evaluator?.versions[0];
  const [type, setType] = useState(evaluator?.type ?? "");
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [category, setCategory] = useState("custom");
  const [note, setNote] = useState("");
  const [config, setConfig] = useState<Json>(current?.config ?? {});
  const [threshold, setThreshold] = useState(String(current?.threshold ?? 1));
  const [broken, setBroken] = useState<Record<string, string | null>>({});
  const [error, setError] = useState<string | null>(null);
  const [dirty, setDirty] = useState(false);
  useUnsavedWarning(dirty);
  const chosen = data.items.find((t) => t.type === type);
  const pick = (t: EvaluatorType) => { setType(t.type); setConfig(defaults(t.config_schema)); setThreshold(String(t.default_threshold)); if (!name) setName(t.title); setBroken({}); setDirty(true); };
  const limit = Number(threshold);
  const ready = chosen && !Object.values(broken).some(Boolean) && threshold !== "" && limit >= 0 && limit <= 1 && (evaluator || name.trim());
  const save = () => run(async () => {
    setError(null);
    if (evaluator) await api.post(p(`/evaluators/${evaluator.id}/versions`), { config, threshold: limit, note });
    const id = evaluator?.id ?? (await api.post<{ id: string }>(p("/evaluators"), { name: name.trim(), description, category, type, config, threshold: limit, note })).id;
    setDirty(false);
    toast(evaluator ? "Saved as a new version" : `${name} is ready`);
    router.push(`/evaluations/${id}`);
  }, setError);
  return (
    <div className="space-y-4">
      {!evaluator && (
        <Panel title="What kind of check?" note="Objective checks decide whether a run passes. Model opinions are shown beside them and never change the result.">
          <div role="radiogroup" aria-label="Evaluator type" className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
            {[...data.items].sort((a, b) => a.title.localeCompare(b.title)).map((t) => {
              const locked = !t.enabled || (t.type === "python_code" && !can(...LEAD));
              return (
                <button key={t.type} type="button" role="radio" aria-checked={type === t.type} disabled={locked} onClick={() => pick(t)} className={cx("rounded-lg border p-3.5 text-left disabled:opacity-50", type === t.type ? "border-gold/70 bg-gold/8" : "border-line-strong hover:border-soft/50")}>
                  <span className="flex flex-wrap items-center justify-between gap-2"><span className="font-medium">{t.title}</span><Nature value={t.nature} /></span>
                  <span className="mt-1.5 block text-[13px] text-soft">{t.description}{!t.enabled && " Switched off on this server."}{t.enabled && locked && " Only owners and administrators can create one."}</span>
                </button>
              );
            })}
          </div>
        </Panel>
      )}
      {chosen && (
        <div className="grid items-start gap-4 xl:grid-cols-[minmax(0,1.25fr)_minmax(0,1fr)]">
          <Panel title={evaluator ? "New version" : "Settings"}>
            <div className="space-y-5">
              {!evaluator && <div className="grid gap-5 lg:grid-cols-2">
                <Field label="Name" required>{(f) => <Input {...f} maxLength={120} value={name} onChange={(e) => { setName(e.target.value); setDirty(true); }} />}</Field>
                <Field label="Category">{(f) => <Input {...f} maxLength={60} list="categories" value={category} onChange={(e) => setCategory(e.target.value)} />}</Field>
                <datalist id="categories">{["correctness", "tool use", "format", "quality", "safety", "latency"].map((c) => <option key={c} value={c} />)}</datalist>
                <Field label="Description" required={false} className="lg:col-span-2">{(f) => <Textarea {...f} rows={2} value={description} onChange={(e) => setDescription(e.target.value)} />}</Field>
              </div>}
              <SchemaForm key={type} schema={chosen.config_schema} value={config} onChange={(v) => { setConfig(v); setDirty(true); }} onProblem={(k, t) => setBroken((b) => ({ ...b, [k]: t }))} choices={type === "llm_judge" ? { dimension: Object.keys(data.dimensions).map((d) => ({ value: d, label: d.replaceAll("_", " ") })), provider: ["synthetic", "openai", "anthropic", "gemini", "openai_compatible"].map((x) => ({ value: x, label: x.replaceAll("_", " ") })) } : {}} />
              {type === "llm_judge" && <Notice tone="gold">Use a different model from the one being judged. When both are the same, the score is marked and left out of every agreement figure.</Notice>}
              <div className="grid gap-5 sm:grid-cols-2">
                <Field label="Passing score" hint="From 0 to 1" error={limit < 0 || limit > 1 ? "Use a value from 0 to 1" : null}>{(f) => <Input {...f} type="number" min={0} max={1} step={0.05} value={threshold} onChange={(e) => { setThreshold(e.target.value); setDirty(true); }} />}</Field>
                <Field label="Version note" required={false}>{(f) => <Input {...f} maxLength={500} value={note} onChange={(e) => setNote(e.target.value)} />}</Field>
              </div>
              {error && <Notice tone="crimson">{error}</Notice>}
              <div className="flex justify-end gap-2"><ButtonLink variant="ghost" href={evaluator ? `/evaluations/${evaluator.id}` : "/evaluations?tab=evaluators"}>Cancel</ButtonLink><Button variant="primary" busy={busy} disabled={!ready} onClick={save}>{evaluator ? "Save new version" : "Create evaluator"}</Button></div>
            </div>
          </Panel>
          <Tester type={type} config={config} threshold={limit} ready={Boolean(chosen) && !Object.values(broken).some(Boolean)} />
        </div>
      )}
    </div>
  );
}

function Tester({ type, config, threshold, ready }: { type: string; config: Json; threshold: number; ready: boolean }) {
  const { p } = useSession();
  const { busy, run } = useAction();
  const runs = useApi<{ items: RunRow[] }>(p("/runs" + query({ limit: 25, status: "completed" })));
  const [mode, setMode] = useState("sample");
  const [runId, setRunId] = useState("");
  const [input, setInput] = useState("What is 6 x 7?");
  const [output, setOutput] = useState("The answer is 42.");
  const [expected, setExpected] = useState("42");
  const [criteria, setCriteria] = useState<unknown>(null);
  const [result, setResult] = useState<TestResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const parsed = useMemo(() => { try { return /^\s*[[{\d"]/.test(expected) ? (JSON.parse(expected) as unknown) : expected; } catch { return expected; } }, [expected]);
  const test = () => run(async () => {
    setError(null);
    const body = mode === "run" ? { run_id: runId } : { input, output, expected: parsed, criteria: criteria ?? {} };
    setResult(await api.post<TestResult>(p("/evaluators/test"), { type, config, threshold: Number.isFinite(threshold) ? threshold : 1, ...body }));
  }, (e) => { setResult(null); setError(e); });
  return (
    <Panel title="Try it before saving" className="xl:sticky xl:top-5">
      <div className="space-y-4">
        <Tabs label="Test data" value={mode} onChange={setMode} items={[{ id: "sample", label: "Typed sample" }, { id: "run", label: "Stored run" }]} />
        {mode === "sample" ? <>
          <Field label="Task">{(f) => <Textarea {...f} rows={2} value={input} onChange={(e) => setInput(e.target.value)} />}</Field>
          <Field label="Answer to check">{(f) => <Textarea {...f} rows={2} value={output} onChange={(e) => setOutput(e.target.value)} />}</Field>
          <Field label="Expected answer" required={false}>{(f) => <Input {...f} value={expected} onChange={(e) => setExpected(e.target.value)} />}</Field>
          <JsonField label="Test criteria" value={criteria} onChange={setCriteria} rows={3} hint='For example {"required_fields": ["name"]}' />
        </> : <Field label="Run">{(f) => <Select {...f} value={runId} onChange={(e) => setRunId(e.target.value)}><option value="">Choose a run</option>{runs.data?.items.map((r) => <option key={r.id} value={r.id}>#{r.number} {r.agent_name}: {r.preview?.slice(0, 50)}</option>)}</Select>}</Field>}
        <Button icon={FlaskConical} busy={busy} disabled={!ready || (mode === "run" && !runId)} onClick={test}>Test</Button>
        {error && <Notice tone="crimson">{error}</Notice>}
        {result && (
          <div className="space-y-3 border-t border-line pt-4">
            <dl className="grid grid-cols-3 gap-3 text-sm"><Fact label="Result"><Status value={result.status === "scored" ? (result.passed ? "pass" : "fail") : result.status} /></Fact><Fact label="Score"><span className="num font-semibold">{result.score?.toFixed(2) ?? "n/a"}</span></Fact><Fact label="Passing score">{result.threshold}</Fact></dl>
            <p className="text-sm text-soft">{result.explanation}</p>
            {result.evidence !== null && result.evidence !== undefined && <Code title="Evidence" text={pretty(result.evidence)} max="12rem" />}
          </div>
        )}
      </div>
    </Panel>
  );
}
