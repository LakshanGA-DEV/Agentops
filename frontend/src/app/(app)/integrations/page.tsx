"use client";

import { Cable, KeyRound, Pencil, Plus, PlugZap, Trash2 } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { PageHeader } from "@/components/shell";
import { Async, Badge, Button, Confirm, Dialog, Field, IconButton, Input, Notice, Panel, Status, Table, Tabs, useToast } from "@/components/ui";
import { api } from "@/lib/api";
import { ago, dateTime, integer, money } from "@/lib/format";
import { useAction, useApi, useQueryState } from "@/lib/hooks";
import { BUILD, LEAD, useSession } from "@/lib/session";
import type { Credential, Integrations, PriceEntry, PriceVersion, Provider } from "@/lib/types";

function CredentialDialog({ provider, credential, onClose, onSaved }: { provider: Provider; credential?: Credential; onClose: () => void; onSaved: () => void }) {
  const { p } = useSession();
  const toast = useToast();
  const { busy, run } = useAction();
  const [label, setLabel] = useState(credential?.label ?? provider.name);
  const [url, setUrl] = useState(credential?.base_url ?? "");
  const [secret, setSecret] = useState("");
  const [error, setError] = useState<string | null>(null);
  const save = () => run(async () => {
    const id = credential ? (await api.patch<Credential>(p(`/credentials/${credential.id}`), { label, base_url: url, ...(secret ? { secret } : {}) })).id : (await api.post<Credential>(p("/credentials"), { provider: provider.id, label, base_url: url, secret })).id;
    const tested = await api.post<Credential>(p(`/credentials/${id}/test`));
    toast(tested.status === "connected" ? tested.status_detail : `Saved, but the test failed: ${tested.status_detail}`, tested.status === "connected" ? "mint" : "crimson");
    onSaved();
  }, setError);
  return (
    <Dialog open onClose={onClose} title={credential ? `Change ${credential.label}` : `Connect ${provider.name}`} footer={<><Button onClick={onClose}>Cancel</Button><Button variant="primary" busy={busy} disabled={!label.trim() || (!credential && provider.needs_key && !secret) || (provider.needs_url && !url)} onClick={save}>Save and test</Button></>}>
      <form className="space-y-4" autoComplete="off" onSubmit={(e) => { e.preventDefault(); void save(); }}>
        <Field label="Label" required>{(f) => <Input {...f} maxLength={120} value={label} onChange={(e) => setLabel(e.target.value)} />}</Field>
        <Field label="Base URL" required={provider.needs_url} hint={provider.id === "openai_compatible" ? "For example http://localhost:11434/v1 for Ollama. Local addresses need AGENTOPS_ALLOW_PRIVATE_ENDPOINTS=true." : "Leave empty for the provider's own address"}>{(f) => <Input {...f} type="url" value={url} onChange={(e) => setUrl(e.target.value)} />}</Field>
        <Field label="API key" required={provider.needs_key && !credential} hint={credential ? "Leave empty to keep the current key. A new address needs the key again." : "Encrypted before it is stored, and never shown again"}>{(f) => <Input {...f} type="password" autoComplete="new-password" value={secret} onChange={(e) => setSecret(e.target.value)} />}</Field>
        {provider.docs && <p className="text-[13px]"><a className="text-gold-hi underline underline-offset-4" href={provider.docs} target="_blank" rel="noreferrer">Provider documentation</a></p>}
        {error && <Notice tone="crimson">{error}</Notice>}
      </form>
    </Dialog>
  );
}

function Providers({ data, reload }: { data: Integrations; reload: () => void }) {
  const { p, can } = useSession();
  const toast = useToast();
  const { busy, run } = useAction();
  const [open, setOpen] = useState<{ provider: Provider; credential?: Credential } | null>(null);
  const [removing, setRemoving] = useState<Credential | null>(null);
  const test = (c: Credential) => run(async () => { const r = await api.post<Credential>(p(`/credentials/${c.id}/test`)); toast(r.status_detail, r.status === "connected" ? "mint" : "crimson"); reload(); }, (e) => toast(e, "crimson"));
  return (
    <div className="space-y-4">
      <ul className="grid gap-4 md:grid-cols-2 2xl:grid-cols-3">
        {data.providers.map((x) => (
          <li key={x.id} className="panel flex flex-col p-5">
            <div className="flex items-start justify-between gap-3"><h2 className="font-semibold">{x.name}</h2>{x.id === "synthetic" ? <Status value="connected" /> : x.credentials.length ? <Status value={x.credentials.some((c) => c.status === "connected") ? "connected" : x.credentials[0]!.status} /> : <Badge>Available</Badge>}</div>
            <p className="mt-1 flex-1 text-[13px] text-soft">{x.description}</p>
            {x.credentials.length > 0 && <ul className="mt-4 space-y-2">{x.credentials.map((c) => (
              <li key={c.id} className="rounded-md border border-line px-3 py-2 text-[13px]">
                <div className="flex items-center gap-2"><KeyRound className="size-4 text-gold" aria-hidden /><span className="min-w-0 flex-1 truncate">{c.label} <span className="text-mute">{c.secret_hint}</span></span>
                  {can(...BUILD) && <Button small variant="ghost" icon={PlugZap} busy={busy} onClick={() => test(c)}>Test</Button>}{can(...LEAD) && <><IconButton label={`Change ${c.label}`} icon={Pencil} onClick={() => setOpen({ provider: x, credential: c })} /><IconButton label={`Disconnect ${c.label}`} icon={Trash2} onClick={() => setRemoving(c)} /></>}</div>
                {c.base_url && <code className="block truncate text-xs text-mute">{c.base_url}</code>}
                <p className={c.status === "failed" ? "text-[#ff7484]" : "text-mute"}>{c.status_detail || "Not tested yet"}{c.last_tested_at && `, ${ago(c.last_tested_at)}`}</p>
              </li>))}</ul>}
            {x.id !== "synthetic" && can(...LEAD) && <Button small className="mt-4 self-start" icon={Plus} onClick={() => setOpen({ provider: x })}>{x.credentials.length ? "Add another" : "Connect"}</Button>}
          </li>
        ))}
      </ul>
      <Panel title="Report from your own agents" note={`${integer(data.active_api_keys)} active API keys`}>
        <ul className="grid gap-4 md:grid-cols-3">{data.frameworks.map((x) => <li key={x.id} className="flex flex-col rounded-lg border border-line p-4"><span className="flex items-center gap-2 font-medium"><Cable className="size-4 text-azure" aria-hidden />{x.name}</span><span className="mt-1 flex-1 text-[13px] text-soft">{x.description}</span><span className="mt-2 text-[13px] text-mute">{x.runs ? `${integer(x.runs)} runs received, last ${ago(x.last_run_at)}` : "Nothing received yet"}</span><Link href={`/developer?tab=${x.id === "opentelemetry" ? "otel" : "sdk"}`} className="mt-3 text-[13px] text-gold-hi hover:underline">Set it up</Link></li>)}</ul>
      </Panel>
      {open && <CredentialDialog provider={open.provider} credential={open.credential} onClose={() => setOpen(null)} onSaved={() => { setOpen(null); reload(); }} />}
      <Confirm open={!!removing} onClose={() => setRemoving(null)} title="Disconnect this provider?" action="Disconnect" onConfirm={async () => { await api.delete(p(`/credentials/${removing!.id}`)); toast("Disconnected"); reload(); }}><p>The stored key for {removing?.label} is deleted. Agents and models that use it will fail until you connect it again. The key still works at the provider, so revoke it there if it may have leaked.</p></Confirm>
    </div>
  );
}

const BLANK: PriceEntry = { provider: "openai", model: "", input_per_million: 0, output_per_million: 0, cached_input_per_million: null, source: "", retrieved_at: "" };
function Prices() {
  const { p } = useSession();
  const prices = useApi<{ current: PriceVersion | null; versions: PriceVersion[] }>(p("/prices"));
  return <Async resource={prices}>{(d) => <PriceTable key={d.current?.id} data={d} reload={() => void prices.reload()} />}</Async>;
}

function PriceTable({ data, reload }: { data: { current: PriceVersion | null; versions: PriceVersion[] }; reload: () => void }) {
  const { p, can } = useSession();
  const toast = useToast();
  const { busy, run } = useAction();
  const [rows, setRows] = useState<PriceEntry[]>(data.current?.entries ?? []);
  const [note, setNote] = useState("");
  const [error, setError] = useState<string | null>(null);
  const lead = can(...LEAD);
  const dirty = JSON.stringify(rows) !== JSON.stringify(data.current?.entries ?? []);
  const change = (i: number, n: Partial<PriceEntry>) => setRows(rows.map((r, k) => (k === i ? { ...r, ...n } : r)));
  const save = () => run(async () => { await api.post(p("/prices"), { entries: rows, note }); toast("Saved as a new price table"); reload(); }, setError);
  const number = (i: number, key: "input_per_million" | "output_per_million" | "cached_input_per_million", label: string) => <Input aria-label={`${label}, row ${i + 1}`} type="number" min={0} step="any" disabled={!lead} value={rows[i]![key] ?? ""} onChange={(e) => change(i, { [key]: e.target.value === "" ? (key === "cached_input_per_million" ? null : 0) : Number(e.target.value) })} />;
  return (
    <div className="space-y-4">
      <Notice title="AgentOps ships no real prices">Prices change, so enter them from your provider&rsquo;s page with the source and the date. A model without a price shows its cost as unavailable, never as zero.</Notice>
      <Panel title={data.current ? `Price table, version ${data.current.number}` : "Price table"} note="US dollars per million tokens. Recorded costs keep the version they were computed with." actions={lead && <Button small icon={Plus} onClick={() => setRows([...rows, { ...BLANK, retrieved_at: new Date().toISOString().slice(0, 10) }])}>Add model</Button>}>
        <div className="relative overflow-x-auto"><table className="w-full min-w-[860px] text-left text-sm"><caption className="sr-only">Prices</caption><thead><tr className="text-[13px] text-mute">{["Provider", "Model", "Input", "Cached input", "Output", "Source", "Read on", ""].map((h) => <th key={h} scope="col" className="px-1.5 pb-2 font-medium">{h || <span className="sr-only">Remove</span>}</th>)}</tr></thead>
          <tbody>{rows.map((r, i) => <tr key={i}>
            <td className="p-1.5"><Input aria-label={`Provider, row ${i + 1}`} disabled={!lead} value={r.provider} onChange={(e) => change(i, { provider: e.target.value })} /></td><td className="p-1.5"><Input aria-label={`Model, row ${i + 1}`} disabled={!lead} value={r.model} onChange={(e) => change(i, { model: e.target.value })} /></td>
            <td className="w-28 p-1.5">{number(i, "input_per_million", "Input price")}</td><td className="w-28 p-1.5">{number(i, "cached_input_per_million", "Cached input price")}</td><td className="w-28 p-1.5">{number(i, "output_per_million", "Output price")}</td>
            <td className="p-1.5"><Input aria-label={`Source, row ${i + 1}`} placeholder="Link or document" disabled={!lead} value={r.source} onChange={(e) => change(i, { source: e.target.value })} /></td><td className="w-36 p-1.5"><Input aria-label={`Read on, row ${i + 1}`} type="date" disabled={!lead} value={r.retrieved_at ?? ""} onChange={(e) => change(i, { retrieved_at: e.target.value })} /></td>
            <td className="p-1.5">{lead && <IconButton label={`Remove row ${i + 1}`} icon={Trash2} onClick={() => setRows(rows.filter((_, k) => k !== i))} />}</td></tr>)}</tbody></table></div>
        {!rows.length && <p className="text-sm text-soft">No prices yet.</p>}
        {error && <div className="mt-4"><Notice tone="crimson">{error}</Notice></div>}
        {dirty && lead && <div className="mt-5 flex flex-wrap items-end gap-3 border-t border-line pt-4"><Field label="Note" required={false} className="min-w-56 flex-1">{(f) => <Input {...f} value={note} onChange={(e) => setNote(e.target.value)} />}</Field><Button onClick={() => setRows(data.current?.entries ?? [])}>Discard</Button><Button variant="primary" busy={busy} disabled={rows.some((r) => !r.model.trim() || !r.source.trim())} onClick={save}>Save new version</Button></div>}
      </Panel>
      <Panel flush title="History"><Table caption="Price table versions" rows={data.versions} rowKey={(v) => v.id} columns={[{ key: "n", header: "Version", cell: (v) => <span className="font-medium">{v.number}</span> }, { key: "o", header: "Note", cell: (v) => <span className="text-soft">{v.note}</span> }, { key: "e", header: "Models", cell: (v) => <span className="text-[13px] text-mute">{v.entries.map((x) => `${x.model} ${money(x.input_per_million)}/${money(x.output_per_million)}`).join(", ")}</span> }, { key: "d", header: "Saved", hide: "sm", cell: (v) => <span className="whitespace-nowrap text-mute">{dateTime(v.created_at)}</span> }]} /></Panel>
    </div>
  );
}

export default function IntegrationsPage() {
  const { p } = useSession();
  const [f, set] = useQueryState({ tab: "providers" });
  const data = useApi<Integrations>(p("/integrations"));
  return (
    <>
      <PageHeader title="Integrations" subtitle="Model providers, your own agents, and prices" />
      <div className="mb-4"><Tabs label="Integration sections" value={f.tab} onChange={(tab) => set({ tab })} items={[{ id: "providers", label: "Connections" }, { id: "prices", label: "Prices" }]} /></div>
      {f.tab === "prices" ? <Prices /> : <Async resource={data}>{(d) => <Providers data={d} reload={() => void data.reload()} />}</Async>}
    </>
  );
}
