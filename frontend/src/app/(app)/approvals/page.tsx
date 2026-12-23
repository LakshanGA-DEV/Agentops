"use client";

import { Check, LockKeyhole, X } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { PageHeader } from "@/components/shell";
import { Async, Button, Code, Dialog, Empty, Fact, Field, Notice, Panel, Risk, Status, SyntheticBadge, Table, Tabs, Textarea, useToast } from "@/components/ui";
import { api, query } from "@/lib/api";
import { ago, dateTime, pretty, title } from "@/lib/format";
import { useAction, useApi, useQueryState } from "@/lib/hooks";
import { LEAD, useSession } from "@/lib/session";
import type { Approval } from "@/lib/types";

function Decide({ approval: a, onClose, onDone }: { approval: Approval; onClose: () => void; onDone: () => void }) {
  const { p, can } = useSession();
  const toast = useToast();
  const { busy, run } = useAction();
  const [note, setNote] = useState("");
  const [error, setError] = useState<string | null>(null);
  const allowed = can(...LEAD, "reviewer") && a.status === "pending";
  const decide = (decision: "approved" | "rejected") => run(async () => { await api.post(p(`/approvals/${a.id}/decide`), { decision, note, payload_hash: a.payload_hash }); toast(decision === "approved" ? "Approved. The run continues." : "Rejected. The agent was told why."); onDone(); }, setError);
  return (
    <Dialog open side onClose={onClose} title={title(a.action)} footer={allowed ? <><Button variant="danger" icon={X} busy={busy} disabled={!note.trim()} onClick={() => decide("rejected")}>Reject</Button><Button variant="primary" icon={Check} busy={busy} onClick={() => decide("approved")}>Approve</Button></> : undefined}>
      <div className="space-y-5">
        <dl className="grid grid-cols-2 gap-4 text-sm"><Fact label="State"><Status value={a.status} /></Fact><Fact label="Risk"><Risk level={a.risk} /></Fact><Fact label="Agent">{a.agent_name}</Fact><Fact label="Kind">{title(a.action_category)}</Fact><Fact label="Asked">{dateTime(a.requested_at)}</Fact><Fact label={a.status === "pending" ? "Expires" : "Decided"}>{dateTime(a.status === "pending" ? a.expires_at : a.decided_at)}</Fact></dl>
        {a.reason && <p className="text-sm"><span className="text-mute">Why it was stopped: </span>{a.reason}</p>}
        {a.task && <Code title="The agent's task" text={a.task} max="8rem" />}
        <Code title="Exactly what will be done" text={pretty(a.payload)} max="18rem" />
        <p className="text-[13px] text-mute">Your decision covers this exact content. If it changes, a new decision is needed.</p>
        {a.run_id && <p className="text-sm"><Link className="text-gold-hi underline underline-offset-4" href={`/traces/${a.run_id}`}>Open run {a.run_number ? `#${a.run_number}` : ""}</Link></p>}
        {allowed ? <Field label="Note" hint="Needed when you reject">{(f) => <Textarea {...f} rows={3} value={note} onChange={(e) => setNote(e.target.value)} />}</Field> : a.status === "pending" ? <Notice tone="gold">Your role cannot decide this. An owner, administrator or reviewer can.</Notice> : a.reviewer_name && <p className="text-sm text-soft">{a.reviewer_name}: {a.decision_note || "no note"}</p>}
        {error && <Notice tone="crimson">{error}</Notice>}
      </div>
    </Dialog>
  );
}

export default function ApprovalsPage() {
  const { p } = useSession();
  const [f, set] = useQueryState({ status: "pending", open: "" });
  const list = useApi<{ counts: Record<string, number>; items: Approval[] }>(p("/approvals" + query({ status: f.status === "all" ? "" : f.status })), 5_000);
  const everything = useApi<{ items: Approval[] }>(f.open ? p("/approvals") : null);
  const c = list.data?.counts ?? {};
  const open = [...(list.data?.items ?? []), ...(everything.data?.items ?? [])].find((a) => a.id === f.open);
  return (
    <>
      <PageHeader title="Approvals" subtitle="Sensitive actions wait here until a person decides" />
      <div className="mb-4"><Tabs label="Approval state" value={f.status} onChange={(status) => set({ status })} items={[{ id: "pending", label: "Waiting", count: c.pending ?? 0 }, { id: "approved", label: "Approved", count: c.approved ?? 0 }, { id: "rejected", label: "Rejected", count: c.rejected ?? 0 }, { id: "expired", label: "Expired", count: c.expired ?? 0 }, { id: "all", label: "All" }]} /></div>
      <Async resource={list}>
        {(d) => (
          <Panel flush>
            <Table caption="Approvals" rows={d.items} rowKey={(a) => a.id} onSelect={(a) => set({ open: a.id })} selected={f.open} empty={<Empty icon={LockKeyhole} title={f.status === "pending" ? "Nothing is waiting" : "Nothing here"}>Tools set to &ldquo;Ask a person&rdquo; stop here before they act.</Empty>} columns={[
              { key: "a", header: "Action", cell: (a) => <span className="flex items-center gap-2 font-medium">{title(a.action)}{a.synthetic && <SyntheticBadge />}</span> }, { key: "r", header: "Risk", cell: (a) => <Risk level={a.risk} /> }, { key: "s", header: "State", cell: (a) => <Status value={a.status} /> },
              { key: "g", header: "Agent", hide: "sm", cell: (a) => a.agent_name }, { key: "t", header: "Task", hide: "lg", cell: (a) => <span className="block max-w-sm truncate text-soft">{a.task}</span> }, { key: "w", header: "Asked", hide: "md", cell: (a) => <span className="whitespace-nowrap text-mute">{ago(a.requested_at)}</span> }, { key: "b", header: "Decided by", hide: "lg", cell: (a) => a.reviewer_name || "" },
            ]} />
          </Panel>
        )}
      </Async>
      {open && <Decide key={open.id} approval={open} onClose={() => set({ open: "" })} onDone={() => { set({ open: "" }); void list.reload(); }} />}
    </>
  );
}
