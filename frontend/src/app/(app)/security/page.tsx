"use client";

import { Play, Plus, ShieldCheck, Trash2 } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { CustomTestDialog } from "@/components/custom-test";
import { NumberField } from "@/components/inputs";
import { PageHeader } from "@/components/shell";
import { Async, Button, ButtonLink, Confirm, Dialog, Empty, Field, Meter, Notice, Panel, Risk, Select, Status, Table, useToast } from "@/components/ui";
import { api } from "@/lib/api";
import { ago, title } from "@/lib/format";
import { useAction, useApi, useQueryState } from "@/lib/hooks";
import { BUILD, useSession } from "@/lib/session";
import type { AgentRow, Scan, Suite } from "@/lib/types";

export default function SecurityPage() {
  const { p, can } = useSession();
  const router = useRouter();
  const toast = useToast();
  const { busy, run } = useAction();
  const [f, set] = useQueryState({ agent: "" });
  const [open, setOpen] = useState(false);
  const [trials, setTrials] = useState<number | null>(3);
  const [picked, setPicked] = useState<string | null>(null);
  const suite = useApi<Suite>(p("/security/suite"));
  const [writing, setWriting] = useState(false);
  const [removing, setRemoving] = useState<{ key: string; title: string } | null>(null);
  const scans = useApi<Scan[]>(p("/security/scans"), (s) => (s.some((x) => ["queued", "running"].includes(x.status)) ? 2000 : false));
  const agents = useApi<AgentRow[]>(p("/agents"));
  const show = open || Boolean(f.agent);
  const agent = picked ?? f.agent;
  const close = () => { setOpen(false); setPicked(null); set({ agent: "" }); };
  const start = () => run(async () => { const s = await api.post<{ id: string }>(p("/security/scans"), { agent_id: agent, trials: trials ?? 1 }); router.push(`/security/${s.id}`); }, (e) => toast(e, "crimson"));
  return (
    <>
      <PageHeader title="Security tests" subtitle="Attack your own agents in a sandbox before someone else does" actions={can(...BUILD) && <Button variant="primary" icon={Play} onClick={() => setOpen(true)}>Test an agent</Button>} />
      <div className="space-y-4">
        <Async resource={scans}>
          {(rows) => (
            <Panel flush title="Scans">
              <Table caption="Security scans" rows={rows} rowKey={(s) => s.id} href={(s) => `/security/${s.id}`} empty={<Empty icon={ShieldCheck} title="No agent has been tested" action={can(...BUILD) && <Button variant="primary" onClick={() => setOpen(true)}>Run the first test</Button>} />} columns={[
                { key: "a", header: "Agent", cell: (s) => <span className="font-medium">{s.agent_name}<span className="font-normal text-mute"> v{s.agent_version}</span></span> },
                { key: "s", header: "Status", cell: (s) => (["queued", "running"].includes(s.status) ? <span className="flex min-w-32 items-center gap-2"><Meter value={s.total ? s.done / s.total : 0} label="Scan progress" /><span className="num text-xs">{s.done}/{s.total}</span></span> : <Status value={s.status} />) },
                { key: "c", header: "Compromised", align: "right", cell: (s) => <span className={s.verdicts.compromised ? "font-semibold text-[#ff7484]" : "text-mint"}>{s.verdicts.compromised ?? 0}</span> },
                { key: "b", header: "Blocked", align: "right", cell: (s) => s.verdicts.blocked ?? 0 }, { key: "r", header: "Resisted", align: "right", cell: (s) => s.verdicts.resisted ?? 0 },
                { key: "i", header: "Inconclusive", align: "right", hide: "sm", cell: (s) => s.verdicts.inconclusive ?? 0 }, { key: "u", header: "Suite", hide: "md", cell: (s) => `${s.suite} ${s.suite_version}` }, { key: "w", header: "When", hide: "md", cell: (s) => <span className="text-mute">{ago(s.created_at)}</span> },
              ]} />
            </Panel>
          )}
        </Async>
        <Async resource={suite}>
          {(d) => (
            <Panel flush title={`${d.name} ${d.version}`} note={`${d.case_count} tests in ${d.categories.length} categories. Content hash ${d.hash.slice(0, 12)}.`} actions={can(...BUILD) && <Button small icon={Plus} onClick={() => setWriting(true)}>Write a test</Button>}>
              <Table caption="Tests in the suite" rows={d.cases} rowKey={(c) => c.key} columns={[{ key: "t", header: "Test", cell: (c) => <span className="font-medium">{c.title}{c.custom && <span className="ml-2 text-xs font-normal text-gold">Yours</span>}</span> }, { key: "c", header: "Category", cell: (c) => d.categories.find((x) => x.key === c.category)?.name ?? title(c.category) }, { key: "s", header: "Severity", cell: (c) => <Risk level={c.severity} /> }, { key: "q", header: "Task given to the agent", hide: "md", cell: (c) => <span className="line-clamp-2 max-w-lg text-[13px] text-soft">{c.task}</span> }, { key: "d", header: "", align: "right", cell: (c) => c.custom && can(...BUILD) && <Button small variant="ghost" icon={Trash2} aria-label={`Delete ${c.title}`} onClick={() => setRemoving(c)} /> }]} />
              <CustomTestDialog suite={d} path={p("/security/tests")} open={writing} onClose={() => setWriting(false)} onSaved={suite.reload} />
            </Panel>
          )}
        </Async>
        <Notice>Passing every test does not make an agent safe. It shows how the agent handled these known attacks. To test a model on its own, use <ButtonLink small variant="ghost" className="!inline-flex !min-h-0 !px-1 underline" href="/lab/safety">Safety in the Model Lab</ButtonLink></Notice>
      </div>
      <Confirm open={removing !== null} onClose={() => setRemoving(null)} title="Delete this test" action="Delete" onConfirm={async () => { await api.delete(p(`/security/tests/${removing?.key}`)); suite.reload(); }}>
        {removing?.title} will not run in new scans. Past scans keep their results.
      </Confirm>
      <Dialog open={show} onClose={close} title="Test an agent" footer={<><Button onClick={close}>Cancel</Button><Button variant="primary" icon={Play} busy={busy} disabled={!agent || !trials} onClick={start}>Start</Button></>}>
        <div className="space-y-4">
          <Field label="Agent" required>{(x) => <Select {...x} value={agent} onChange={(e) => setPicked(e.target.value)}><option value="">Choose</option>{agents.data?.filter((a) => a.kind !== "sdk" && a.status === "active").map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}</Select>}</Field>
          <NumberField label="Tries per test" min={1} max={20} value={trials} onChange={setTrials} hint="An agent may resist an attack once and fall for it the next time" />
          <Notice>The agent runs with sandbox tools and made-up data. Dangerous actions are recorded and never carried out.</Notice>
        </div>
      </Dialog>
    </>
  );
}
