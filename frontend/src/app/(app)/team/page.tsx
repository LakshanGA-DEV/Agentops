"use client";

import { Check, Minus, UserPlus } from "lucide-react";
import { useState } from "react";
import { PageHeader } from "@/components/shell";
import { Async, Badge, Button, Checkbox, Confirm, CopyButton, Dialog, Empty, Field, Input, Notice, Pager, Panel, SearchBox, Select, Status, Table, Tabs, useToast } from "@/components/ui";
import { api, query } from "@/lib/api";
import { dateOnly, dateTime, title } from "@/lib/format";
import { useAction, useApi, useDebounced, useQueryState } from "@/lib/hooks";
import { LEAD, useSession } from "@/lib/session";
import type { AuditEntry, Invitation, Member, Role } from "@/lib/types";

const ROLES: Role[] = ["owner", "admin", "researcher", "developer", "reviewer", "viewer"];

function ProjectPicker({ value, onChange }: { value: string[] | null; onChange: (v: string[] | null) => void }) {
  const { workspace } = useSession();
  return <fieldset><legend className="mb-2 text-[13px] font-medium text-soft">Projects</legend><Checkbox checked={value === null} onChange={(v) => onChange(v ? null : [])}>All projects, also new ones</Checkbox>{value !== null && <div className="mt-2.5 space-y-2 pl-6">{workspace.projects.map((x) => <Checkbox key={x.id} checked={value.includes(x.id)} onChange={(v) => onChange(v ? [...value, x.id] : value.filter((i) => i !== x.id))}>{x.name}</Checkbox>)}</div>}</fieldset>;
}

function Members() {
  const { workspace, can, refresh } = useSession();
  const base = `/workspaces/${workspace.id}`;
  const toast = useToast();
  const { busy, run } = useAction();
  const list = useApi<{ members: Member[]; invitations: Invitation[] }>(`${base}/members`);
  const [open, setOpen] = useState(false);
  const [email, setEmail] = useState("");
  const [role, setRole] = useState<Role>("developer");
  const [projects, setProjects] = useState<string[] | null>(null);
  const [link, setLink] = useState<{ email: string; url: string } | null>(null);
  const [editing, setEditing] = useState<Member | null>(null);
  const [removing, setRemoving] = useState<Member | null>(null);
  const [error, setError] = useState<string | null>(null);
  const lead = can(...LEAD);
  const invite = () => run(async () => { const i = await api.post<Invitation>(`${base}/invitations`, { email, role, project_ids: projects }); setLink({ email, url: `${window.location.origin}/signup?invite=${i.token}` }); setOpen(false); setEmail(""); setError(null); await list.reload(); }, setError);
  const save = (m: Member) => run(async () => { await api.patch(`${base}/members/${m.id}`, { role: m.role, status: m.status, all_projects: m.project_ids === null, ...(m.project_ids ? { project_ids: m.project_ids } : {}) }); toast("Saved"); setEditing(null); setError(null); await list.reload(); if (m.is_me) await refresh(); }, setError);
  return (
    <div className="space-y-4">
      {link && <Notice tone="gold" title={`Send this link to ${link.email}`}><p>AgentOps does not send email. The link works once, for this address only, and is not shown again.</p><span className="mt-2 flex flex-wrap items-center gap-2"><code data-testid="invite-link" className="rounded-md border border-line bg-void px-3 py-2 text-[13px] break-all text-ink">{link.url}</code><CopyButton text={link.url} label="Copy link" /><Button small variant="ghost" onClick={() => setLink(null)}>Done</Button></span></Notice>}
      <Async resource={list}>{(d) => <>
        <Panel flush title="Members" actions={lead && <Button variant="primary" icon={UserPlus} onClick={() => setOpen(true)}>Invite</Button>}><Table caption="Members" rows={d.members} rowKey={(m) => m.id} columns={[{ key: "n", header: "Person", cell: (m) => <span><span className="font-medium">{m.name}</span>{m.is_me && <span className="text-mute"> (you)</span>}<span className="block text-[13px] text-mute">{m.email}</span></span> }, { key: "r", header: "Role", cell: (m) => title(m.role) }, { key: "p", header: "Projects", hide: "sm", cell: (m) => (m.project_ids === null ? "All" : `${m.project_ids.length} chosen`) }, { key: "s", header: "State", cell: (m) => <Status value={m.status} /> }, { key: "j", header: "Joined", hide: "md", cell: (m) => <span className="text-mute">{dateOnly(m.created_at)}</span> }, { key: "x", header: "Actions", cell: (m) => lead && <span className="flex gap-1"><Button small variant="ghost" onClick={() => { setError(null); setEditing(m); }}>Change</Button>{!m.is_me && <Button small variant="ghost" onClick={() => setRemoving(m)}>Remove</Button>}</span> }]} /></Panel>
        {d.invitations.length > 0 && <Panel flush title="Invitations"><Table caption="Invitations" rows={d.invitations} rowKey={(i) => i.id} columns={[{ key: "e", header: "Email", cell: (i) => i.email }, { key: "r", header: "Role", cell: (i) => title(i.role) }, { key: "s", header: "State", cell: (i) => <Status value={i.status} /> }, { key: "x", header: "Expires", hide: "sm", cell: (i) => <span className="text-mute">{dateTime(i.expires_at)}</span> }, { key: "a", header: "Action", cell: (i) => (lead && i.status === "pending" ? <Button small variant="ghost" busy={busy} onClick={() => void run(async () => { await api.delete(`${base}/invitations/${i.id}`); toast("Withdrawn"); await list.reload(); }, (e) => toast(e, "crimson"))}>Withdraw</Button> : null) }]} /></Panel>}
      </>}</Async>
      <Dialog open={open} onClose={() => setOpen(false)} title="Invite someone" footer={<><Button onClick={() => setOpen(false)}>Cancel</Button><Button variant="primary" busy={busy} disabled={!email.includes("@")} onClick={invite}>Create link</Button></>}><div className="space-y-5"><Field label="Email" required>{(f) => <Input {...f} type="email" autoFocus value={email} onChange={(e) => setEmail(e.target.value)} />}</Field><Field label="Role">{(f) => <Select {...f} value={role} onChange={(e) => setRole(e.target.value as Role)}>{ROLES.map((r) => <option key={r} value={r}>{title(r)}</option>)}</Select>}</Field><ProjectPicker value={projects} onChange={setProjects} />{error && <Notice tone="crimson">{error}</Notice>}</div></Dialog>
      {editing && <Dialog open onClose={() => setEditing(null)} title={editing.name} footer={<><Button onClick={() => setEditing(null)}>Cancel</Button><Button variant="primary" busy={busy} onClick={() => save(editing)}>Save</Button></>}><div className="space-y-5"><Field label="Role">{(f) => <Select {...f} value={editing.role} onChange={(e) => setEditing({ ...editing, role: e.target.value as Role })}>{ROLES.map((r) => <option key={r} value={r}>{title(r)}</option>)}</Select>}</Field><Field label="State" hint="A suspended member cannot open anything in this workspace">{(f) => <Select {...f} value={editing.status} onChange={(e) => setEditing({ ...editing, status: e.target.value as Member["status"] })}><option value="active">Active</option><option value="suspended">Suspended</option></Select>}</Field><ProjectPicker value={editing.project_ids} onChange={(v) => setEditing({ ...editing, project_ids: v })} />{error && <Notice tone="crimson">{error}</Notice>}</div></Dialog>}
      <Confirm open={!!removing} onClose={() => setRemoving(null)} title={`Remove ${removing?.name}?`} action="Remove" onConfirm={async () => { await api.delete(`${base}/members/${removing!.id}`); toast("Removed"); await list.reload(); }}><p>They lose access at once. What they created stays.</p></Confirm>
    </div>
  );
}

function Matrix() {
  const { workspace } = useSession();
  const matrix = useApi<{ roles: Role[]; permissions: { key: string; description: string; roles: Role[] }[]; my_role: Role }>(`/workspaces/${workspace.id}/permissions`);
  return <Async resource={matrix}>{(d) => <Panel flush title="What each role may do" note="The server enforces exactly this table."><Table caption="Permissions by role" rows={d.permissions} rowKey={(x) => x.key} columns={[{ key: "p", header: "Permission", cell: (x) => x.description }, ...d.roles.map((r) => ({ key: r, header: `${title(r)}${r === d.my_role ? " (you)" : ""}`, cell: (x: (typeof d.permissions)[number]) => (x.roles.includes(r) ? <Check className="size-4 text-mint" aria-label="Yes" /> : <Minus className="size-4 text-line-strong" aria-label="No" />) }))]} /></Panel>}</Async>;
}

function Audit() {
  const { workspace } = useSession();
  const [f, set] = useQueryState({ q: "", offset: "0" });
  const term = useDebounced(f.q);
  const log = useApi<{ total: number; items: AuditEntry[] }>(`/workspaces/${workspace.id}/audit${query({ q: term, limit: 50, offset: f.offset })}`);
  return <><SearchBox className="mb-4 max-w-sm" placeholder="Search people and targets" value={f.q} onChange={(q) => set({ q, offset: "0" })} /><Async resource={log}>{(d) => <Panel flush title="Audit history" note="Sensitive changes. Entries cannot be edited here."><Table caption="Audit history" rows={d.items} rowKey={(a) => a.id} empty={<Empty title="No entries" />} columns={[{ key: "w", header: "When", cell: (a) => <span className="whitespace-nowrap text-mute">{dateTime(a.created_at)}</span> }, { key: "p", header: "Who", cell: (a) => a.actor }, { key: "a", header: "What", cell: (a) => <Badge>{a.action}</Badge> }, { key: "t", header: "Target", cell: (a) => a.target }, { key: "d", header: "Details", hide: "md", cell: (a) => <code className="line-clamp-2 max-w-md text-xs break-all text-mute">{Object.keys(a.details).length ? JSON.stringify(a.details) : ""}</code> }]} /><Pager total={d.total} limit={50} offset={Number(f.offset)} onChange={(o) => set({ offset: String(o) })} /></Panel>}</Async></>;
}

export default function TeamPage() {
  const { workspace, can } = useSession();
  const [f, set] = useQueryState({ tab: "members" });
  const lead = can(...LEAD);
  return (
    <>
      <PageHeader title="Team" subtitle={workspace.name} />
      <div className="mb-4"><Tabs label="Team sections" value={f.tab} onChange={(tab) => set({ tab })} items={[{ id: "members", label: "Members" }, { id: "roles", label: "Roles" }, ...(lead ? [{ id: "audit", label: "Audit history" }] : [])]} /></div>
      {f.tab === "members" && <Members />}{f.tab === "roles" && <Matrix />}{f.tab === "audit" && lead && <Audit />}
    </>
  );
}
