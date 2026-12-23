"use client";

import { ArrowRight, Check, FlaskConical, Rocket, Sparkles } from "lucide-react";
import { useSearchParams } from "next/navigation";
import { Suspense, useCallback, useEffect, useState, type ReactNode } from "react";
import { Wordmark } from "@/components/brand";
import { NumberField, Steps } from "@/components/inputs";
import { Button, ErrorState, Field, Input, Notice, Select, Skeleton, Textarea } from "@/components/ui";
import { api, ApiError, message } from "@/lib/api";
import { useAction } from "@/lib/hooks";
import { applyPreferences, LEAD, rememberProject } from "@/lib/session";
import type { Credential, DatasetRow, EvaluatorRow, Integrations, Me, Project, Workspace } from "@/lib/types";

const STEPS = ["Welcome", "Workspace", "Project", "Provider", "Agent", "Dataset", "Benchmark", "Done"];
interface Progress { step?: number | string; project_id?: string; agent_id?: string; dataset_id?: string; benchmark_id?: string; model?: string; provider?: string; completed?: boolean }
const TOOLS = ["get_order", "calculator", "unit_convert", "kb_search", "kb_read"];
const SETS = [["support-desk", "Support desk", "Order lookups, totals and knowledge questions"], ["arithmetic", "Arithmetic and units", "The quickest one: single calculations"]] as const;

/** A full load, so that the session is read again with the new project. */
const go = (path: string) => window.location.assign(path);

function Choice({ name, value, checked, onChange, title, text }: { name: string; value: string; checked: boolean; onChange: () => void; title: string; text: string }) {
  return <label className={`flex cursor-pointer gap-3 rounded-lg border p-4 ${checked ? "border-gold bg-gold/8" : "border-line hover:border-line-strong"}`}><input type="radio" name={name} value={value} checked={checked} onChange={onChange} className="mt-1 accent-gold" /><span><span className="block font-medium">{title}</span><span className="mt-0.5 block text-[13px] text-soft">{text}</span></span></label>;
}

function Wizard({ me, fresh }: { me: Me; fresh: boolean }) {
  const { busy, run } = useAction();
  const [error, setError] = useState<string | null>(null);
  const [workspace, setWorkspace] = useState<Workspace | undefined>(() => me.workspaces.find((w) => LEAD.includes(w.role)));
  const saved = (workspace?.onboarding ?? {}) as Progress;
  // An unfinished set-up continues where it stopped. "New project" starts at the project step.
  const resume = !fresh && !saved.completed && typeof saved.step === "number";
  const [progress, setProgress] = useState<Progress>(resume ? saved : {});
  const [step, setStep] = useState<number>(resume ? (saved.step as number) : fresh && workspace ? 2 : 0);
  const [providers, setProviders] = useState<Integrations["providers"]>([]);
  const [f, setF] = useState({ workspace: workspace?.name ?? `${me.user.name}'s workspace`, organisation: workspace?.organization?.name ?? "", industry: workspace?.organization?.industry ?? "", project: "", description: "", provider: "synthetic", key: "", url: "", model: "sim-comet", agent: "Support Agent", prompt: "You are a support agent. Use the tools to look things up before you answer. If you cannot find something, say so.", dataset: "support-desk", trials: 3 as number | null });
  const set = (n: Partial<typeof f>) => setF((x) => ({ ...x, ...n }));
  const project = progress.project_id;
  const first = !workspace?.projects?.length;

  const load = useCallback(async () => { if (project) setProviders((await api.get<Integrations>(`/projects/${project}/integrations`)).providers); }, [project]);
  // eslint-disable-next-line react-hooks/set-state-in-effect -- the state is set after the request returns
  useEffect(() => { void load().catch((e) => setError(message(e))); }, [load]);

  const next = async (to: number, more: Progress = {}, w = workspace) => {
    const state = { ...progress, ...more, step: to, completed: to === 7 };
    if (w) await api.patch(`/workspaces/${w.id}`, { onboarding: state });
    setProgress(state);
    setStep(to);
    setError(null);
    window.scrollTo(0, 0);
  };
  const act = (work: () => Promise<unknown>) => void run(work, setError);

  const saveWorkspace = () => act(async () => {
    const organization = { name: f.organisation, industry: f.industry };
    const w = workspace ? await api.patch<Workspace>(`/workspaces/${workspace.id}`, { name: f.workspace, organization }) : await api.post<Workspace>("/workspaces", { name: f.workspace, organization });
    setWorkspace({ ...workspace, ...w } as Workspace);
    await next(2, {}, w);
  });
  const saveProject = () => act(async () => {
    const x = project ? await api.patch<Project>(`/projects/${project}`, { name: f.project, description: f.description }) : await api.post<Project>("/projects", { workspace_id: workspace!.id, name: f.project, description: f.description });
    rememberProject(x.id);
    await next(3, { project_id: x.id });
  });
  const demo = () => act(async () => {
    const w = workspace ?? await api.post<Workspace>("/workspaces", { name: f.workspace, organization: {} });
    const x = await api.post<Project>("/projects/demo", { workspace_id: w.id });
    rememberProject(x.id);
    await api.patch(`/workspaces/${w.id}`, { onboarding: { completed: true, step: 7 } });
    // Its runs are really executed. Waiting a little avoids a half-filled first impression.
    for (let i = 0; i < 90 && !(await api.get<{ ready: boolean }>(`/projects/${x.id}/demo`)).ready; i++) await new Promise((done) => setTimeout(done, 1000));
    go("/overview");
  });
  const saveProvider = () => act(async () => {
    if (f.provider !== "synthetic") {
      const made = await api.post<Credential>(`/projects/${project}/credentials`, { provider: f.provider, label: providers.find((x) => x.id === f.provider)?.name, base_url: f.url, secret: f.key });
      const tested = await api.post<Credential>(`/projects/${project}/credentials/${made.id}/test`);
      set({ key: "" });
      if (tested.status !== "connected") {
        await api.delete(`/projects/${project}/credentials/${made.id}`);
        throw new Error(`The connection did not work: ${tested.status_detail}`);
      }
    }
    await next(4, { provider: f.provider });
  });
  const saveAgent = () => act(async () => {
    const provider = progress.provider ?? "synthetic";
    const a = await api.post<{ id: string }>(`/projects/${project}/agents`, { name: f.agent, description: "Made during set-up", kind: "model", config: { provider, model: f.model, system_prompt: f.prompt, tools: TOOLS.map((name) => ({ name, permission: "allow" })) } });
    await next(5, { agent_id: a.id });
  });
  const saveDataset = () => act(async () => {
    const d = await api.post<DatasetRow>(`/projects/${project}/datasets/builtin/${f.dataset}`);
    await next(6, { dataset_id: d.id });
  });
  const startBenchmark = () => act(async () => {
    await api.post(`/projects/${project}/evaluators/defaults`);
    const evaluators = (await api.get<EvaluatorRow[]>(`/projects/${project}/evaluators`)).filter((e) => e.nature === "objective");
    const set = (await api.get<{ items: DatasetRow[] }>(`/projects/${project}/datasets`)).items.find((d) => d.id === progress.dataset_id)!;
    const b = await api.post<{ id: string }>(`/projects/${project}/benchmarks`, { name: "First benchmark", dataset_version_id: set.current_version_id, trials: f.trials ?? 3, seed: 0, evaluator_version_ids: evaluators.map((e) => e.version.id), configurations: [{ agent_id: progress.agent_id, label: "", overrides: {} }] });
    await next(7, { benchmark_id: b.id });
  });
  const provider = providers.find((x) => x.id === f.provider);
  const actions = (label: string, onClick: () => void, ready: boolean) => <div className="mt-7 flex justify-end"><Button variant="primary" icon={ArrowRight} busy={busy} disabled={!ready} onClick={onClick}>{label}</Button></div>;

  const screens: ReactNode[] = [
    <div key={0}><h1 className="text-2xl font-semibold">Welcome, {me.user.name.split(" ")[0]}</h1><p className="mt-2 text-soft">Create a project, connect a model, and measure your first agent. No API key is needed: a built-in simulator can stand in for a model.</p>
      <div className="mt-7 grid gap-4 sm:grid-cols-2"><button type="button" onClick={() => setStep(1)} className="rounded-xl border border-gold/60 bg-gold/8 p-5 text-left hover:bg-gold/14"><Rocket className="size-6 text-gold" aria-hidden /><span className="mt-3 block font-semibold">Set up my own project</span><span className="mt-1 block text-[13px] text-soft">Seven short steps. You can stop and come back.</span></button><button type="button" disabled={busy} onClick={demo} className="rounded-xl border border-line p-5 text-left hover:border-line-strong disabled:opacity-60"><Sparkles className="size-6 text-violet" aria-hidden /><span className="mt-3 block font-semibold">{busy ? "Running the demo agents" : "Look around first"}</span><span className="mt-1 block text-[13px] text-soft">A demo project with synthetic data. It takes about 15 seconds.</span></button></div></div>,
    <div key={1}><h1 className="text-xl font-semibold">Your workspace</h1><p className="mt-1.5 text-sm text-soft">People, roles and projects belong to a workspace.</p><div className="mt-6 space-y-5"><Field label="Workspace name" required>{(x) => <Input {...x} autoFocus maxLength={120} value={f.workspace} onChange={(e) => set({ workspace: e.target.value })} />}</Field><div className="grid gap-5 sm:grid-cols-2"><Field label="Organisation" required={false}>{(x) => <Input {...x} value={f.organisation} onChange={(e) => set({ organisation: e.target.value })} />}</Field><Field label="Field of work" required={false}>{(x) => <Input {...x} value={f.industry} onChange={(e) => set({ industry: e.target.value })} />}</Field></div></div>{actions("Continue", saveWorkspace, !!f.workspace.trim())}</div>,
    <div key={2}><h1 className="text-xl font-semibold">{first ? "Your first project" : "New project"}</h1><p className="mt-1.5 text-sm text-soft">Agents, runs, datasets and keys stay inside one project.</p><div className="mt-6 space-y-5"><Field label="Project name" required>{(x) => <Input {...x} autoFocus maxLength={120} value={f.project} onChange={(e) => set({ project: e.target.value })} placeholder="Customer support" />}</Field><Field label="Description" required={false}>{(x) => <Textarea {...x} rows={2} value={f.description} onChange={(e) => set({ description: e.target.value })} />}</Field></div>{actions("Create project", saveProject, !!f.project.trim() && !!workspace)}</div>,
    <div key={3}><h1 className="text-xl font-semibold">Connect a model</h1><p className="mt-1.5 text-sm text-soft">The simulator is free and offline. Its results are always labelled synthetic.</p><fieldset className="mt-6 grid gap-3"><legend className="sr-only">Provider</legend>{providers.map((x) => <Choice key={x.id} name="provider" value={x.id} checked={f.provider === x.id} onChange={() => set({ provider: x.id, model: x.id === "synthetic" ? "sim-comet" : "" })} title={x.name} text={x.description} />)}</fieldset>
      {provider && provider.id !== "synthetic" && <div className="mt-5 space-y-4">{provider.needs_url && <Field label="Base URL" required>{(x) => <Input {...x} type="url" value={f.url} onChange={(e) => set({ url: e.target.value })} />}</Field>}<Field label="API key" required={provider.needs_key} hint="Encrypted before it is stored, and never shown again">{(x) => <Input {...x} type="password" autoComplete="new-password" value={f.key} onChange={(e) => set({ key: e.target.value })} />}</Field></div>}{actions(f.provider === "synthetic" ? "Use the simulator" : "Connect and test", saveProvider, !!provider && (!provider.needs_key || !!f.key) && (!provider.needs_url || !!f.url))}</div>,
    <div key={4}><h1 className="text-xl font-semibold">Your first agent</h1><p className="mt-1.5 text-sm text-soft">A model, instructions, and five safe tools that only read made-up data. You can change all of it later.</p><div className="mt-6 space-y-5"><div className="grid gap-5 sm:grid-cols-2"><Field label="Name" required>{(x) => <Input {...x} maxLength={120} value={f.agent} onChange={(e) => set({ agent: e.target.value })} />}</Field><Field label="Model" required>{(x) => (progress.provider ?? "synthetic") === "synthetic" ? <Select {...x} value={f.model} onChange={(e) => set({ model: e.target.value })}><option value="sim-atlas">sim-atlas: slow and careful</option><option value="sim-comet">sim-comet: in between</option><option value="sim-ember">sim-ember: fast and careless</option></Select> : <Input {...x} value={f.model} onChange={(e) => set({ model: e.target.value })} placeholder="The provider's model ID" />}</Field></div><Field label="Instructions" required>{(x) => <Textarea {...x} rows={4} value={f.prompt} onChange={(e) => set({ prompt: e.target.value })} />}</Field></div>{actions("Create agent", saveAgent, !!f.agent.trim() && !!f.model.trim())}</div>,
    <div key={5}><h1 className="text-xl font-semibold">Test cases</h1><p className="mt-1.5 text-sm text-soft">Start with a made-up set. You can import your own CSV or JSON Lines file later.</p><fieldset className="mt-6 grid gap-3"><legend className="sr-only">Dataset</legend>{SETS.map(([key, title, text]) => <Choice key={key} name="dataset" value={key} checked={f.dataset === key} onChange={() => set({ dataset: key })} title={title} text={text} />)}</fieldset>{actions("Add dataset", saveDataset, true)}</div>,
    <div key={6}><h1 className="text-xl font-semibold">Your first benchmark</h1><p className="mt-1.5 text-sm text-soft">Each task runs several times, because an agent that succeeds once may fail the next time.</p><div className="mt-6 max-w-xs"><NumberField label="Trials per task" min={1} max={10} value={f.trials} onChange={(v) => set({ trials: v })} /></div>{progress.provider && progress.provider !== "synthetic" && <div className="mt-5"><Notice tone="gold" title="This calls a real model">Every task is sent to your provider {f.trials ?? 3} times, with several calls each. Your provider may charge for them.</Notice></div>}{actions("Start benchmark", startBenchmark, !!f.trials && !!progress.agent_id && !!progress.dataset_id)}</div>,
    <div key={7} className="text-center"><span className="mx-auto grid size-14 place-items-center rounded-full border border-mint/50 bg-mint/12"><Check className="size-7 text-mint" aria-hidden /></span><h1 className="mt-5 text-2xl font-semibold">Everything is set up</h1><p className="mx-auto mt-2 max-w-md text-soft">{progress.benchmark_id ? "Your first benchmark is running. Watch the results come in, then open a failed run to see what went wrong." : "Your project is ready."}</p><div className="mt-7 flex flex-wrap justify-center gap-3">{progress.benchmark_id && <Button variant="primary" icon={FlaskConical} onClick={() => go(`/benchmarks/${progress.benchmark_id}`)}>Watch the benchmark</Button>}<Button onClick={() => go("/overview")}>Open the overview</Button></div></div>,
  ];
  if (!workspace && me.workspaces.length) return <Notice tone="gold" title="No project is shared with you yet">Ask an owner or administrator of {me.workspaces[0]!.name} to give you access to a project, then reload this page.</Notice>;
  return (
    <>
      <div className="mb-6"><Steps label="Set-up progress" items={STEPS} current={step} /></div>
      <div className="panel p-7 sm:p-9">{screens[step]}{error && <div className="mt-5"><Notice tone="crimson">{error}</Notice></div>}</div>
      <div className="mt-5 flex justify-between text-sm">{step > 0 && step < 3 && !(fresh && step === 2) ? <Button variant="ghost" onClick={() => setStep(step - 1)}>Back</Button> : <span />}{(project && step > 2 && step < 7) || fresh ? <Button variant="ghost" onClick={() => go("/overview")}>Leave set-up</Button> : null}</div>
    </>
  );
}

function Onboarding() {
  const fresh = useSearchParams().get("new") === "1";
  const [me, setMe] = useState<Me | null>(null);
  const [error, setError] = useState<string | null>(null);
  const load = useCallback(() => {
    api.get<Me>("/auth/me").then((x) => { applyPreferences(x.user.preferences); setError(null); setMe(x); }, (e) => (e instanceof ApiError && e.status === 401 ? go("/login?next=/onboarding") : setError(message(e))));
  }, []);
  useEffect(load, [load]);
  if (error) return <ErrorState text={error} retry={load} />;
  return me ? <Wizard me={me} fresh={fresh} /> : <Skeleton className="h-96" />;
}

export default function OnboardingPage() {
  return <div className="frame min-h-dvh"><div className="aurora" aria-hidden /><main className="mx-auto max-w-3xl px-6 py-12"><div className="mb-9"><Wordmark /></div><Suspense fallback={<Skeleton className="h-96" />}><Onboarding /></Suspense></main></div>;
}
