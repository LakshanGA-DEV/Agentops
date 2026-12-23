"use client";

import { Calculator, Play, ShieldAlert } from "lucide-react";
import { useRouter, useSearchParams } from "next/navigation";
import { useState } from "react";
import { NumberField } from "@/components/inputs";
import { PageHeader } from "@/components/shell";
import { Async, Button, ButtonLink, Checkbox, Empty, Fact, Field, Input, Notice, Panel, Select, Status, SyntheticBadge, Textarea, Toggle } from "@/components/ui";
import { api } from "@/lib/api";
import { integer, money, title } from "@/lib/format";
import { useAction, useApi } from "@/lib/hooks";
import { useSession } from "@/lib/session";
import type { ExperimentRow, LabCatalogue, LabEstimate, LabIntegrity, LabModel, Project } from "@/lib/types";

interface Estimates { items: LabEstimate[]; requests: number; over_request_limit: boolean; request_limit: number; authorization_required: boolean }

export default function NewEvaluationPage() {
  const { p } = useSession();
  const router = useRouter();
  const params = useSearchParams();
  const estimating = useAction();
  const starting = useAction();
  const catalogue = useApi<LabCatalogue>(p("/lab/benchmarks"));
  const models = useApi<LabModel[]>(p("/lab/models"));
  const experiments = useApi<ExperimentRow[]>(p("/experiments"));
  const project = useApi<Project>(p());
  const capability = params.get("capability") ?? "";
  const usable = catalogue.data?.items.filter((b) => b.governance.capability) ?? [];
  const [picked, setPicked] = useState(params.get("dataset") ?? "");
  const dataset = picked || (capability ? usable.find((b) => b.governance.capability === capability)?.dataset_id ?? "" : "");
  const benchmark = usable.find((b) => b.dataset_id === dataset);
  const [chosen, setChosen] = useState<string[]>(params.get("model") ? [params.get("model")!] : []);
  const [f, setF] = useState({ name: "", trials: 1 as number | null, seed: 0 as number | null, sample: null as number | null, system: "", temperature: null as number | null, max_tokens: 1024 as number | null, confidence: "" as "" | "none" | "verbalized" | "logprobs", concurrency: 2 as number | null, stream: false, max_cost_usd: null as number | null, max_total_tokens: null as number | null, experiment_id: params.get("experiment") ?? "", use_holdout: false });
  const [estimate, setEstimate] = useState<Estimates | null>(null);
  const [agreed, setAgreed] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const integrity = useApi<LabIntegrity>(dataset ? p(`/lab/benchmarks/${dataset}/integrity`) : null);
  // Any change makes the estimate out of date, so it has to be made again before starting.
  const set = (n: Partial<typeof f>) => { setF((x) => ({ ...x, ...n })); setEstimate(null); setAgreed(false); };
  const confidence = f.confidence || ((benchmark?.governance.confidence as "none" | "verbalized") ?? "none");
  const holdout = benchmark?.governance.split === "holdout";
  const body = () => ({ name: f.name, profile_ids: chosen, dataset_id: dataset, trials: f.trials ?? 1, seed: f.seed ?? 0, sample: f.sample, system: f.system, temperature: f.temperature, max_tokens: f.max_tokens ?? 1024, confidence, concurrency: f.concurrency ?? 2, stream: f.stream, max_cost_usd: f.max_cost_usd, max_total_tokens: f.max_total_tokens, experiment_id: f.experiment_id || null, use_holdout: f.use_holdout });
  const check = () => estimating.run(async () => { setError(null); setEstimate(await api.post<Estimates>(p("/lab/evaluations/estimate"), body())); }, setError);
  const start = () => starting.run(async () => {
    setError(null);
    const authorizations = agreed ? estimate!.items.filter((i) => i.authorization_required).map((i) => i.authorization_token) : [];
    const made = await api.post<{ ids: string[] }>(p("/lab/evaluations"), { ...body(), authorizations });
    router.push(made.ids.length === 1 ? `/lab/evaluations/${made.ids[0]}` : "/lab/history");
  }, setError);
  const limits = project.data?.settings.execution;
  const problems = integrity.data?.checks.filter((c) => ["warn", "fail"].includes(c.status)) ?? [];
  const active = models.data?.filter((m) => m.active) ?? [];
  return (
    <>
      <PageHeader back={{ href: "/lab/history", label: "Evaluation history" }} title="New model evaluation" subtitle="Nothing is sent to a model until you press Start" />
      <Async resource={catalogue}>
        {(d) => !usable.length ? <div className="panel"><Empty title="Add a benchmark first" action={<ButtonLink variant="primary" href="/lab/benchmarks?tab=suites">Show benchmarks</ButtonLink>} /></div> : models.data && !active.length ? <div className="panel"><Empty title="Register a model first" action={<ButtonLink variant="primary" href="/lab/models/new">Register a model</ButtonLink>} /></div> : (
          <div className="grid items-start gap-4 xl:grid-cols-[minmax(0,1fr)_340px]">
            <div className="space-y-4">
              <Panel title="1. Benchmark">
                <Field label="Benchmark" required>{(x) => <Select {...x} value={dataset} onChange={(e) => { setPicked(e.target.value); set({ sample: null, confidence: "", use_holdout: false }); }}><option value="">Choose</option>{Object.entries(d.capabilities).map(([k, c]) => { const rows = usable.filter((b) => b.governance.capability === k); return rows.length ? <optgroup key={k} label={c.name}>{rows.map((b) => <option key={b.dataset_id} value={b.dataset_id}>{b.name}, {b.cases} cases</option>)}</optgroup> : null; })}</Select>}</Field>
                {benchmark && <div className="mt-4 space-y-3 text-sm"><p className="text-soft">{benchmark.governance.objective}</p><p className="text-[13px] text-mute">Scoring: {benchmark.governance.scoring} Licence: {benchmark.governance.license || "not stated"}.</p>
                  {problems.length > 0 ? <Notice tone="gold" title="Before you rely on this data"><ul className="list-disc pl-4">{problems.map((c) => <li key={c.key}>{c.title}: {c.detail}</li>)}</ul></Notice> : integrity.data && <p className="flex items-center gap-2 text-[13px]"><Status value="pass" /> No duplicates, leaks or broken references found</p>}
                  <p className="text-[13px]">Acceptance: {benchmark.governance.acceptance?.criteria.length ? benchmark.governance.acceptance.criteria.map((c) => `${d.acceptance_metrics[c.metric]?.name} ${d.acceptance_metrics[c.metric]?.direction === "min" ? "at least" : "at most"} ${d.acceptance_metrics[c.metric]?.unit === "share" ? `${c.threshold * 100}%` : c.threshold}`).join(", ") : "none set, so there will be no verdict"} <ButtonLink small variant="ghost" href={`/lab/benchmarks/${dataset}`}>Look inside</ButtonLink></p>
                  {holdout && <Notice tone="gold" title="This is a holdout set"><Checkbox checked={f.use_holdout} onChange={(v) => set({ use_holdout: v })}>I want to use it now, for a final check. Tuning on it would spoil it.</Checkbox></Notice>}</div>}
              </Panel>
              <Panel title="2. Models" note="Up to six. Each one gets the same questions and settings.">
                <div className="grid gap-3 sm:grid-cols-2">{active.map((m) => { const blocked = benchmark?.governance.modality === "image" && !(m.modalities.includes("image") && m.adapter.images); return <Checkbox key={m.id} disabled={blocked || (!chosen.includes(m.id) && chosen.length >= 6)} checked={chosen.includes(m.id) && !blocked} onChange={(v) => { setChosen(v ? [...chosen, m.id] : chosen.filter((x) => x !== m.id)); setEstimate(null); setAgreed(false); }}><span className="flex flex-wrap items-center gap-2 font-medium">{m.name}{m.adapter.synthetic ? <SyntheticBadge /> : <Status value={m.status} />}</span><span className="block text-[13px] text-mute">{blocked ? "Does not accept images" : `${m.provider} / ${m.model}`}</span></Checkbox>; })}</div>
              </Panel>
              <Panel title="3. Settings">
                <div className="grid gap-5 sm:grid-cols-2 lg:grid-cols-3">
                  <NumberField label="Trials per question" min={1} max={50} value={f.trials} onChange={(v) => set({ trials: v })} hint="More than one shows how steady it is" /><NumberField label="Longest answer (tokens)" min={8} max={128000} value={f.max_tokens} onChange={(v) => set({ max_tokens: v })} hint="Reasoning models need more" /><NumberField label="Temperature" optional min={0} max={2} step={0.1} value={f.temperature} onChange={(v) => set({ temperature: v })} hint="Empty uses the provider's default" />
                  <NumberField label="Only a random sample of" optional min={1} max={benchmark?.cases} value={f.sample} onChange={(v) => set({ sample: v })} hint={benchmark ? `Empty means all ${benchmark.cases}` : undefined} /><NumberField label="Seed" min={0} value={f.seed} onChange={(v) => set({ seed: v })} /><NumberField label="Requests at once" min={1} max={32} value={f.concurrency} onChange={(v) => set({ concurrency: v })} hint={limits ? `The project allows ${limits.max_concurrency}` : undefined} />
                  <Field label="Confidence" hint="Needed for calibration">{(x) => <Select {...x} value={confidence} onChange={(e) => set({ confidence: e.target.value as typeof f.confidence })}><option value="none">Do not ask</option><option value="verbalized">Ask the model to state it</option><option value="logprobs">Read token probabilities</option></Select>}</Field>
                  <NumberField label="Stop at cost ($)" optional min={0} step={0.1} value={f.max_cost_usd} onChange={(v) => set({ max_cost_usd: v })} hint={limits ? `Empty uses the project limit, ${money(limits.max_eval_cost_usd)}` : undefined} /><NumberField label="Stop at tokens" optional min={1} value={f.max_total_tokens} onChange={(v) => set({ max_total_tokens: v })} hint={limits ? `Empty uses ${integer(limits.max_eval_tokens)}` : undefined} />
                </div>
                <div className="mt-5 grid gap-5 sm:grid-cols-2"><Field label="System message" required={false}>{(x) => <Textarea {...x} rows={2} value={f.system} onChange={(e) => set({ system: e.target.value })} />}</Field><div><Toggle label="Stream the answers" hint="Measures the time to the first token, where the provider supports it" checked={f.stream} onChange={(v) => set({ stream: v })} /></div>
                  <Field label="Name" required={false}>{(x) => <Input {...x} maxLength={200} placeholder={benchmark ? `${benchmark.name} and the model's name` : ""} value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} />}</Field><Field label="Experiment" required={false}>{(x) => <Select {...x} value={f.experiment_id} onChange={(e) => setF({ ...f, experiment_id: e.target.value })}><option value="">None</option>{experiments.data?.map((e) => <option key={e.id} value={e.id}>{e.code}: {e.title}</option>)}</Select>}</Field></div>
              </Panel>
            </div>
            <Panel title="4. Estimate and start" className="xl:sticky xl:top-5">
              {!estimate ? <p className="text-sm text-soft">See how many requests this makes and what it could cost. Estimating sends nothing.</p> : (
                <div className="space-y-4">
                  {estimate.items.map((i) => <div key={i.profile_id} className="rounded-lg border border-line p-3"><h3 className="flex items-center gap-2 text-sm font-medium">{i.name}{i.synthetic && <SyntheticBadge />}</h3><dl className="mt-3 grid grid-cols-2 gap-3 text-[13px]"><Fact label="Requests">{integer(i.requests)}<span className="block text-xs text-mute">up to {integer(i.requests_with_retries)} with retries</span></Fact><Fact label="Input tokens">about {integer(i.input_tokens)}</Fact><Fact label="Likely cost">{money(i.cost_usd_likely)}</Fact><Fact label="At most">{money(i.cost_usd_max)}</Fact></dl>{i.warnings.map((w) => <p key={w} className="mt-2 text-[13px] text-gold-hi">{w}</p>)}</div>)}
                  <p className="text-[13px] text-mute">{estimate.items[0]?.method}</p>
                  {estimate.over_request_limit && <Notice tone="crimson">This makes {integer(estimate.requests)} requests. The project allows {integer(estimate.request_limit)} per start.</Notice>}
                  {estimate.authorization_required && <div className="rounded-lg border border-gold/60 bg-gold/8 p-4"><p className="mb-3 flex items-center gap-2 text-sm font-medium text-gold-hi"><ShieldAlert className="size-4" aria-hidden />Your go-ahead is needed</p><ul className="mb-3 list-disc space-y-1 pl-4 text-[13px] text-soft">{[...new Set(estimate.items.flatMap((i) => i.reasons.map((r) => (estimate.items.length > 1 ? `${i.name}: ${r}` : r))))].map((r) => <li key={r}>{r}</li>)}</ul><Checkbox checked={agreed} onChange={setAgreed}>I have read the estimate and accept that this may cost real money.</Checkbox></div>}
                </div>
              )}
              {error && <div className="mt-4"><Notice tone="crimson">{error}</Notice></div>}
              <div className="mt-5 space-y-2.5"><Button className="w-full" icon={Calculator} variant={estimate ? "secondary" : "primary"} busy={estimating.busy} disabled={!dataset || !chosen.length} onClick={check}>{estimate ? "Estimate again" : "Estimate"}</Button>{estimate && <Button className="w-full" variant="primary" icon={Play} busy={starting.busy} disabled={estimate.over_request_limit || (estimate.authorization_required && !agreed) || (holdout && !f.use_holdout)} onClick={start}>Start {estimate.items.length > 1 ? `${estimate.items.length} evaluations` : "evaluation"}</Button>}</div>
              {benchmark && <p className="mt-4 text-[13px] text-mute">Not measured: {d.capabilities[benchmark.governance.capability ?? ""]?.not_measured ?? title(benchmark.governance.capability ?? "")}</p>}
            </Panel>
          </div>
        )}
      </Async>
    </>
  );
}
