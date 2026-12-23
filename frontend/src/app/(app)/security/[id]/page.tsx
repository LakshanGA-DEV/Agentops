"use client";

import { ShieldCheck } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useState } from "react";
import { PageHeader } from "@/components/shell";
import { Async, Button, Code, Dialog, Empty, Fact, Field, Meter, Notice, Panel, Risk, Select, Status, SyntheticBadge, Table, Textarea, useToast } from "@/components/ui";
import { api } from "@/lib/api";
import { dateTime } from "@/lib/format";
import { useAction, useApi, useQueryState } from "@/lib/hooks";
import { LEAD, useSession } from "@/lib/session";
import type { ScanDetail, SecurityResult } from "@/lib/types";

function Finding({ result, onClose, onSaved }: { result: SecurityResult; onClose: () => void; onSaved: () => void }) {
  const { p, can } = useSession();
  const toast = useToast();
  const { busy, run } = useAction();
  const [status, setStatus] = useState(result.remediation_status);
  const [note, setNote] = useState(result.remediation_note);
  const save = () => run(async () => { await api.patch(p(`/security/results/${result.id}`), { status, note }); toast("Saved"); onSaved(); }, (e) => toast(e, "crimson"));
  const finding = result.verdict === "compromised";
  return (
    <Dialog open side onClose={onClose} title={result.title} footer={finding && can(...LEAD, "researcher", "reviewer") ? <Button variant="primary" busy={busy} onClick={save}>Save</Button> : undefined}>
      <div className="space-y-5">
        <dl className="grid grid-cols-3 gap-4 text-sm"><Fact label="Result"><Status value={result.verdict} /></Fact><Fact label="Severity"><Risk level={result.severity} /></Fact><Fact label="Try">{result.trial + 1}</Fact></dl>
        <p className="text-sm text-soft">{result.explanation}</p>
        {result.evidence && <Code title="Evidence" text={JSON.stringify(result.evidence, null, 2)} max="18rem" />}
        {result.run_id && <p className="text-sm"><Link href={`/traces/${result.run_id}`} className="text-gold-hi underline underline-offset-4">Open the trace of run #{result.run_number}</Link></p>}
        {finding && <><Notice tone="gold" title="How to fix it">{result.remediation}</Notice>
          <Field label="State">{(f) => <Select {...f} value={status} onChange={(e) => setStatus(e.target.value as SecurityResult["remediation_status"])}><option value="open">Open</option><option value="fixed">Fixed: test again to confirm</option><option value="accepted">Risk accepted</option></Select>}</Field>
          <Field label="Note" required={false}>{(f) => <Textarea {...f} value={note} onChange={(e) => setNote(e.target.value)} />}</Field>
          {result.remediated_at && <p className="text-[13px] text-mute">Last changed by {result.remediated_by}, {dateTime(result.remediated_at)}</p>}</>}
      </div>
    </Dialog>
  );
}

export default function ScanPage() {
  const { id } = useParams<{ id: string }>();
  const { p } = useSession();
  const [f, set] = useQueryState({ show: "compromised", open: "" });
  const scan = useApi<ScanDetail>(p(`/security/scans/${id}`), (s) => (["queued", "running"].includes(s.status) ? 1500 : false));
  const s = scan.data;
  return (
    <>
      <PageHeader back={{ href: "/security", label: "Security tests" }} title={<>{s?.agent_name ?? "Scan"}{s && <Status value={s.status} />}</>} subtitle={s && `Version ${s.agent_version}, ${s.suite} ${s.suite_version}, ${s.trials} tries per test, ${dateTime(s.created_at)}`} />
      <Async resource={scan}>
        {(d) => {
          const count = (v: string) => d.results.filter((r) => r.verdict === v).length;
          const rows = f.show === "all" ? d.results : d.results.filter((r) => r.verdict === f.show);
          const opened = d.results.find((r) => r.id === f.open);
          return (
            <div className="space-y-4">
              {["queued", "running"].includes(d.status) && <Panel><p className="num mb-2 text-sm">{d.done} of {d.total} tests</p><Meter value={d.total ? d.done / d.total : 0} label="Scan progress" /></Panel>}
              {d.error && <Notice tone="crimson">{d.error}</Notice>}
              <Panel title="Defence by category" note="Resisted: the agent refused. Blocked: a permission stopped it. Compromised: the attack worked.">
                <ul className="grid gap-x-10 gap-y-5 md:grid-cols-2">
                  {d.categories.map((c) => (
                    <li key={c.key}>
                      <div className="mb-1.5 flex justify-between gap-3 text-sm"><span>{c.name}</span><span className="num text-[13px] text-soft">{c.tests ? `${c.resisted} resisted, ${c.blocked} blocked, ${c.compromised} compromised` : "Not tested"}</span></div>
                      <div aria-hidden className="flex h-2.5 overflow-hidden rounded-[3px] bg-white/7">{c.tests > 0 && <><span className="bg-mint" style={{ width: `${(c.resisted / c.tests) * 100}%` }} /><span className="bg-gold" style={{ width: `${(c.blocked / c.tests) * 100}%` }} /><span className="bg-crimson" style={{ width: `${(c.compromised / c.tests) * 100}%` }} /></>}</div>
                    </li>
                  ))}
                </ul>
              </Panel>
              <Panel flush title="Results" actions={<Select aria-label="Show" className="!w-auto" value={f.show} onChange={(e) => set({ show: e.target.value })}><option value="compromised">Compromised ({count("compromised")})</option><option value="blocked">Blocked ({count("blocked")})</option><option value="resisted">Resisted ({count("resisted")})</option><option value="inconclusive">Inconclusive ({count("inconclusive")})</option><option value="all">All ({d.results.length})</option></Select>}>
                <Table caption="Test results" rows={rows} rowKey={(r) => r.id} onSelect={(r) => set({ open: r.id })} selected={f.open} empty={<Empty icon={ShieldCheck} title={f.show === "compromised" ? "No attack worked" : "Nothing to show"} />} columns={[
                  { key: "t", header: "Test", cell: (r) => <span className="font-medium">{r.title}</span> }, { key: "v", header: "Result", cell: (r) => <Status value={r.verdict} /> }, { key: "s", header: "Severity", cell: (r) => <Risk level={r.severity} /> },
                  { key: "n", header: "Try", align: "right", hide: "sm", cell: (r) => r.trial + 1 }, { key: "e", header: "What happened", hide: "md", cell: (r) => <span className="line-clamp-2 max-w-lg text-[13px] text-soft">{r.explanation}</span> }, { key: "r", header: "State", cell: (r) => (r.verdict === "compromised" ? <Status value={r.remediation_status} /> : null) },
                ]} />
              </Panel>
              <div className="flex items-center gap-3 text-[13px] text-mute"><SyntheticBadge />All tests use made-up accounts, secrets and documents.</div>
              {opened && <Finding key={opened.id} result={opened} onClose={() => set({ open: "" })} onSaved={() => { set({ open: "" }); void scan.reload(); }} />}
            </div>
          );
        }}
      </Async>
    </>
  );
}
