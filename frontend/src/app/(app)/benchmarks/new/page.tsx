"use client";

import { Copy, Play, Plus, Trash2 } from "lucide-react";
import { useRouter, useSearchParams } from "next/navigation";
import { useState } from "react";
import { NumberField } from "@/components/inputs";
import { PageHeader } from "@/components/shell";
import { Async, Button, ButtonLink, Checkbox, Empty, Field, IconButton, Input, Nature, Notice, Panel, Select, Skeleton } from "@/components/ui";
import { api } from "@/lib/api";
import { integer } from "@/lib/format";
import { useAction, useApi, type Resource } from "@/lib/hooks";
import { useSession } from "@/lib/session";
import type { AgentDetail, AgentRow, DatasetRow, EvaluatorRow, ExperimentRow, Json } from "@/lib/types";

interface Config { agent_id: string; agent_version_id: string; label: string; model: string; architecture: string }
const BLANK: Config = { agent_id: "", agent_version_id: "", label: "", model: "", architecture: "" };

function ConfigRow({ c, index, agents, change, copy, remove }: { c: Config; index: number; agents: AgentRow[]; change: (n: Partial<Config>) => void; copy: () => void; remove?: () => void }) {
  const { p } = useSession();
  const agent = useApi<AgentDetail>(c.agent_id ? p(`/agents/${c.agent_id}`) : null);
  const base = agents.find((a) => a.id === c.agent_id);
  return (
    <fieldset className="rounded-lg border border-line p-4">
      <legend className="px-1 text-[13px] text-soft">{index === 0 ? "Baseline" : `Configuration ${index + 1}`}</legend>
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-5">
        <Field label="Agent" required>{(f) => <Select {...f} value={c.agent_id} onChange={(e) => change({ agent_id: e.target.value, agent_version_id: "" })}><option value="">Choose</option>{agents.map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}</Select>}</Field>
        <Field label="Version">{(f) => <Select {...f} disabled={!agent.data} value={c.agent_version_id} onChange={(e) => change({ agent_version_id: e.target.value })}><option value="">Current{base ? ` (${base.version})` : ""}</option>{agent.data?.versions.map((v) => <option key={v.id} value={v.id}>{v.number}: {v.note}</option>)}</Select>}</Field>
        <Field label="Swap the model" required={false}>{(f) => <Input {...f} list={`models-${index}`} placeholder={base?.model || "Keep"} value={c.model} onChange={(e) => change({ model: e.target.value })} />}</Field>
        <datalist id={`models-${index}`}>{base?.provider === "synthetic" && ["sim-atlas", "sim-comet", "sim-ember"].map((m) => <option key={m} value={m} />)}</datalist>
        <Field label="Swap the architecture">{(f) => <Select {...f} value={c.architecture} onChange={(e) => change({ architecture: e.target.value })}><option value="">Keep</option><option value="tool_loop">Tool loop</option><option value="plan_then_act">Plan first</option><option value="self_check">Self-check</option></Select>}</Field>
        <Field label="Label" required={false}>{(f) => <Input {...f} placeholder={base ? `${base.name} v${base.version}` : ""} maxLength={160} value={c.label} onChange={(e) => change({ label: e.target.value })} />}</Field>
      </div>
      <div className="mt-3 flex justify-end gap-1"><IconButton label={`Copy configuration ${index + 1}`} icon={Copy} onClick={copy} />{remove && <IconButton label={`Remove configuration ${index + 1}`} icon={Trash2} onClick={remove} />}</div>
    </fieldset>
  );
}

export default function NewBenchmarkPage() {
  const { p } = useSession();
  const router = useRouter();
  const params = useSearchParams();
  const { busy, run } = useAction();
  const datasets = useApi<{ items: DatasetRow[] }>(p("/datasets"));
  const agents = useApi<AgentRow[]>(p("/agents"));
  const evaluators = useApi<EvaluatorRow[]>(p("/evaluators"));
  const experiments = useApi<ExperimentRow[]>(p("/experiments"));
  const [name, setName] = useState("");
  const [dataset, setDataset] = useState(params.get("dataset") ?? "");
  const [configs, setConfigs] = useState<Config[]>([{ ...BLANK, agent_id: params.get("agent") ?? "" }]);
  const [picked, setPicked] = useState<string[] | null>(null);
  const [trials, setTrials] = useState<number | null>(3);
  const [seed, setSeed] = useState<number | null>(0);
  const [experiment, setExperiment] = useState(params.get("experiment") ?? "");
  const [error, setError] = useState<string | null>(null);
  const usable = (evaluators.data ?? []).filter((e) => !e.archived);
  const chosen = picked ?? usable.filter((e) => e.nature === "objective").map((e) => e.version.id);
  const set = datasets.data?.items.find((d) => d.id === dataset);
  const total = (set?.case_count ?? 0) * (trials ?? 0) * configs.length;
  const runnable = (agents.data ?? []).filter((a) => a.kind !== "sdk" && a.status === "active");
  const ready = name.trim() && set && configs.every((c) => c.agent_id) && trials && chosen.length;
  const start = () => run(async () => {
    setError(null);
    const made = await api.post<{ id: string }>(p("/benchmarks"), {
      name: name.trim(), dataset_version_id: set!.current_version_id, trials, seed: seed ?? 0, evaluator_version_ids: chosen, experiment_id: experiment || null,
      configurations: configs.map((c) => { const overrides: Json = {}; if (c.model) overrides.model = c.model; if (c.architecture) overrides.architecture = c.architecture; return { agent_id: c.agent_id, agent_version_id: c.agent_version_id || null, label: c.label, overrides }; }),
    });
    router.push(`/benchmarks/${made.id}`);
  }, setError);
  const swapped = configs.some((c) => c.model && c.architecture);
  return (
    <>
      <PageHeader back={{ href: "/benchmarks", label: "Benchmarks" }} title="New benchmark" subtitle="Change one thing at a time, so that you know what caused a difference" />
      <Async resource={datasets as Resource<{ items: DatasetRow[] }>} skeleton={<Skeleton className="h-96" />}>
        {(d) => !runnable.length && agents.data ? <div className="panel"><Empty title="You need an agent first" action={<ButtonLink href="/agents/new" variant="primary">Create an agent</ButtonLink>} /></div> : (
          <div className="grid items-start gap-4 xl:grid-cols-[minmax(0,1fr)_320px]">
            <div className="space-y-4">
              <Panel title="What to run">
                <div className="grid gap-5 lg:grid-cols-2">
                  <Field label="Name" required>{(f) => <Input {...f} maxLength={200} value={name} onChange={(e) => setName(e.target.value)} placeholder="Comet or Atlas for support?" />}</Field>
                  <Field label="Dataset" required hint={set ? `Version ${set.version}, ${set.case_count} test cases` : d.items.length ? undefined : "Add a dataset first"}>{(f) => <Select {...f} value={dataset} onChange={(e) => setDataset(e.target.value)}><option value="">Choose</option>{d.items.filter((x) => !x.archived && x.kind !== "model").map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}</Select>}</Field>
                  <NumberField label="Trials per task" min={1} max={100} value={trials} onChange={setTrials} hint="Five or more show how steady an agent is" />
                  <NumberField label="Seed" min={0} value={seed} onChange={setSeed} hint="Every configuration gets the same seeds" />
                </div>
              </Panel>
              <Panel title="Agents to compare" note="The first one is the baseline." actions={<Button small icon={Plus} disabled={configs.length >= 12} onClick={() => setConfigs([...configs, { ...BLANK }])}>Add</Button>}>
                <div className="space-y-4">{configs.map((c, i) => <ConfigRow key={i} c={c} index={i} agents={runnable} change={(n) => setConfigs(configs.map((x, k) => (k === i ? { ...x, ...n } : x)))} copy={() => setConfigs([...configs, { ...c, label: "" }])} remove={configs.length > 1 ? () => setConfigs(configs.filter((_, k) => k !== i)) : undefined} />)}</div>
                {swapped && <div className="mt-4"><Notice tone="gold">One configuration changes both the model and the architecture. A difference could then come from either one.</Notice></div>}
              </Panel>
              <Panel title="Evaluators" note="Objective checks decide whether a run passes.">
                {usable.length ? <div className="grid gap-3 lg:grid-cols-2">{usable.map((e) => <Checkbox key={e.id} checked={chosen.includes(e.version.id)} onChange={(v) => setPicked(v ? [...chosen, e.version.id] : chosen.filter((x) => x !== e.version.id))}><span className="flex flex-wrap items-center gap-2">{e.name}<Nature value={e.nature} /></span></Checkbox>)}</div> : <Notice tone="gold" action={<ButtonLink small href="/evaluations">Add evaluators</ButtonLink>}>Without an evaluator, nothing can be scored.</Notice>}
              </Panel>
            </div>
            <Panel title="Summary" className="xl:sticky xl:top-5">
              <p className="num text-3xl font-semibold">{integer(total)}</p><p className="text-sm text-soft">runs: {set?.case_count ?? 0} tasks × {trials ?? 0} trials × {configs.length} {configs.length === 1 ? "agent" : "agents"}</p>
              <div className="mt-5"><Field label="Experiment" required={false}>{(f) => <Select {...f} value={experiment} onChange={(e) => setExperiment(e.target.value)}><option value="">None</option>{experiments.data?.map((x) => <option key={x.id} value={x.id}>{x.code}: {x.title}</option>)}</Select>}</Field></div>
              {trials === 1 && <div className="mt-4"><Notice tone="gold">One trial cannot show how much results vary.</Notice></div>}
              {error && <div className="mt-4"><Notice tone="crimson">{error}</Notice></div>}
              <Button className="mt-5 w-full" variant="primary" icon={Play} busy={busy} disabled={!ready} onClick={start}>Start benchmark</Button>
              <p className="mt-3 text-[13px] text-mute">Actions that need approval are simulated, so nothing real happens.</p>
            </Panel>
          </div>
        )}
      </Async>
    </>
  );
}
