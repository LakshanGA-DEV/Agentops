"use client";

import { KeyRound, Plus, Send, Trash2 } from "lucide-react";
import { useSyncExternalStore, useState } from "react";
import { PageHeader } from "@/components/shell";
import { Async, Badge, Button, Checkbox, Code, Confirm, CopyButton, Dialog, Empty, Field, IconButton, Input, Meter, Notice, Panel, Status, Table, Tabs, useToast } from "@/components/ui";
import { api } from "@/lib/api";
import { ago, dateTime, dayLabel, integer } from "@/lib/format";
import { useAction, useApi, useQueryState } from "@/lib/hooks";
import { LEAD, useSession } from "@/lib/session";
import type { ApiKey, Json, Webhook } from "@/lib/types";

const SCOPES = { ingest: "Send runs and traces", read: "Read back the state of its own runs, and check a quality gate", approvals: "Ask for approval and wait for the answer", run: "Start or repeat a benchmark, for checks in a build pipeline", datasets: "Store datasets that a quality gate has checked", agents: "Connect agents that answer over HTTP" } as const;
const noop = () => () => undefined;
/** The server renders without a window, so the address appears after the page starts. */
const useOrigin = () => useSyncExternalStore(noop, () => window.location.origin, () => "http://localhost:3000");

function Keys() {
  const { p, can } = useSession();
  const toast = useToast();
  const { busy, run } = useAction();
  const keys = useApi<{ items: ApiKey[] }>(p("/api-keys"));
  const usage = useApi<{ date: string; runs: number }[]>(p("/key-usage?days=14"));
  const [open, setOpen] = useState(false);
  const [name, setName] = useState("");
  const [scopes, setScopes] = useState<string[]>(["ingest"]);
  const [made, setMade] = useState<ApiKey | null>(null);
  const [revoking, setRevoking] = useState<ApiKey | null>(null);
  const manage = can(...LEAD, "developer");
  const create = () => run(async () => { const k = await api.post<ApiKey>(p("/api-keys"), { name, scopes }); setOpen(false); setName(""); setMade(k); await keys.reload(); }, (e) => toast(e, "crimson"));
  const most = Math.max(1, ...(usage.data ?? []).map((u) => u.runs));
  return (
    <div className="space-y-4">
      {made && <Notice tone="gold" title="Copy this key now. It is shown only once."><span className="mt-2 flex flex-wrap items-center gap-2"><code data-testid="new-key" className="rounded-md border border-line bg-void px-3 py-2 break-all text-ink">{made.token}</code><CopyButton text={made.token ?? ""} label="Copy key" /><Button small variant="ghost" onClick={() => setMade(null)}>Done</Button></span></Notice>}
      <Async resource={keys}>{(d) => <Panel flush title="API keys" note="Only a hash is stored. Keys can send data; they cannot sign in or change settings." actions={manage && <Button icon={Plus} onClick={() => setOpen(true)}>Create key</Button>}><Table caption="API keys" rows={d.items} rowKey={(k) => k.id} empty={<Empty icon={KeyRound} title="No keys yet">Your own agents need one to report their runs.</Empty>} columns={[{ key: "n", header: "Name", cell: (k) => <span><span className="font-medium">{k.name}</span> <code className="text-xs text-mute">{k.prefix}…</code></span> }, { key: "s", header: "May", cell: (k) => <span className="flex flex-wrap gap-1">{k.scopes.map((s) => <Badge key={s}>{s}</Badge>)}</span> }, { key: "r", header: "Requests", align: "right", cell: (k) => integer(k.request_count) }, { key: "e", header: "Events", align: "right", hide: "sm", cell: (k) => integer(k.event_count) }, { key: "l", header: "Last used", hide: "md", cell: (k) => ago(k.last_used_at) }, { key: "c", header: "Created", hide: "lg", cell: (k) => dateTime(k.created_at) }, { key: "x", header: "State", cell: (k) => k.revoked_at ? <Status value="revoked" /> : manage ? <Button small variant="ghost" onClick={() => setRevoking(k)}>Revoke</Button> : <Status value="active" /> }]} /></Panel>}</Async>
      <Panel title="Runs received" note="From the SDK and OpenTelemetry, last 14 days"><ul className="grid gap-2 sm:grid-cols-2">{usage.data?.map((u) => <li key={u.date} className="grid grid-cols-[56px_1fr_48px] items-center gap-3 text-[13px]"><span className="text-mute">{dayLabel(u.date)}</span><Meter value={u.runs / most} tone="azure" label={`Runs on ${dayLabel(u.date)}`} /><span className="num text-right">{integer(u.runs)}</span></li>)}</ul></Panel>
      <Dialog open={open} onClose={() => setOpen(false)} title="Create an API key" footer={<><Button onClick={() => setOpen(false)}>Cancel</Button><Button variant="primary" busy={busy} disabled={!name.trim() || !scopes.length} onClick={create}>Create</Button></>}>
        <div className="space-y-5"><Field label="Name" required hint="Where it will be used">{(f) => <Input {...f} autoFocus maxLength={120} value={name} onChange={(e) => setName(e.target.value)} placeholder="Support agent, production" />}</Field><fieldset><legend className="mb-2 text-[13px] font-medium text-soft">What it may do</legend><div className="space-y-2">{Object.entries(SCOPES).map(([k, v]) => <Checkbox key={k} checked={scopes.includes(k)} onChange={(on) => setScopes(on ? [...scopes, k] : scopes.filter((s) => s !== k))}>{v}</Checkbox>)}</div></fieldset></div>
      </Dialog>
      <Confirm open={!!revoking} onClose={() => setRevoking(null)} title="Revoke this key?" action="Revoke key" onConfirm={async () => { await api.delete(p(`/api-keys/${revoking!.id}`)); toast("Revoked"); await keys.reload(); }}><p>Anything that uses {revoking?.name} stops working at once. This cannot be undone.</p></Confirm>
    </div>
  );
}

function Sdk() {
  const origin = useOrigin();
  const env = `export AGENTOPS_BASE_URL=${origin}\nexport AGENTOPS_API_KEY=your-key`;
  return (
    <div className="space-y-4">
      <Notice tone="gold" title="Not the package on PyPI">The PyPI package called agentops belongs to another product. This project&rsquo;s SDK is installed from its own repository and imported as agentops_sdk.</Notice>
      <div className="grid items-start gap-4 xl:grid-cols-2">
        <div className="space-y-4">
          <Code title="1. Install, from a clone of the repository" text="pip install ./sdk/python" />
          <Code title="2. Set the address and key" text={env} />
          <Code title="3. Record a run" text={`from agentops_sdk import AgentOps\n\nclient = AgentOps()\n\nwith client.run(agent="research-agent", input="Summarise the findings") as run:\n    with run.tool("search", input={"query": "findings"}) as tool:\n        tool.output = {"hits": 3}\n    with run.model(provider="openai", model="your-model", input="...") as call:\n        call.output = "Three findings."\n        call.usage(input_tokens=812, output_tokens=64)\n    run.output = "Three findings."\n\nclient.flush()`} max="26rem" />
        </div>
        <div className="space-y-4">
          <Code title="LangChain and LangGraph" text={`from agentops_sdk import AgentOps\nfrom agentops_sdk.integrations.langchain import AgentOpsCallbackHandler\n\nclient = AgentOps()\nhandler = AgentOpsCallbackHandler(client, agent="support-graph")\ngraph.invoke({"messages": [...]}, config={"callbacks": [handler]})\nclient.flush()`} />
          <Code title="Ask a person before acting (needs the approvals scope)" text={`from agentops_sdk import AgentOps, ApprovalDenied\n\nclient = AgentOps()\ntry:\n    client.require_approval(\n        action="transfer_funds",\n        payload={"amount": 250, "to": "ACC-104"},\n        category="financial",\n        risk="high",\n    )\n    transfer(250, "ACC-104")\nexcept ApprovalDenied as reason:\n    print("Not allowed:", reason)`} />
          <Notice>If the server cannot be reached, recording never stops your agent. Approval is the opposite: without an answer, the action is refused.</Notice>
        </div>
      </div>
    </div>
  );
}

function OpenTelemetry() {
  const origin = useOrigin();
  return (
    <div className="grid items-start gap-4 xl:grid-cols-2">
      <div className="space-y-4">
        <Panel title="Send traces from any language"><p className="text-sm text-soft">Any OpenTelemetry exporter that speaks OTLP over HTTP works, in JSON or Protobuf. Spans that follow the GenAI conventions become model calls and tool calls with tokens. Other spans are kept as plain steps.</p></Panel>
        <Code title="Environment" text={`OTEL_EXPORTER_OTLP_TRACES_ENDPOINT=${origin}/api/v1/otlp/v1/traces\nOTEL_EXPORTER_OTLP_TRACES_HEADERS="Authorization=Bearer your-key"\nOTEL_EXPORTER_OTLP_TRACES_PROTOCOL=http/protobuf`} />
      </div>
      <Notice tone="gold" title="The GenAI conventions are still changing">Attribute names have moved between releases. AgentOps reads the current names and the older ones listed in docs/API.md. If something shows up as a plain step, its attributes are still in the trace.</Notice>
    </div>
  );
}

function Schema() {
  const schema = useApi<{ version: string; event: Json; data: Record<string, Json> }>("/ingest/schema");
  const [kind, setKind] = useState("run.start");
  return <Async resource={schema}>{(d) => <div className="space-y-4"><Panel title={`Event schema ${d.version}`} note="What the SDK sends. Use it to write a client in another language." actions={<a href="/api/docs" target="_blank" rel="noreferrer" className="text-[13px] text-gold-hi hover:underline">All API routes</a>}><p className="text-sm text-soft">POST a batch of up to 1,000 events to <code>/api/v1/ingest/events</code>. Sending the same event twice is safe: its event_id is stored once.</p></Panel><Tabs label="Event type" value={kind} onChange={setKind} items={Object.keys(d.data).map((k) => ({ id: k, label: k }))} /><div className="grid items-start gap-4 xl:grid-cols-2"><Code title={`data of ${kind}`} text={JSON.stringify(d.data[kind], null, 2)} max="32rem" /><Code title="Every event" text={JSON.stringify(d.event, null, 2)} max="32rem" /></div></div>}</Async>;
}

function Webhooks() {
  const { p, can } = useSession();
  const toast = useToast();
  const { busy, run } = useAction();
  const hooks = useApi<{ items: Webhook[]; events: string[] }>(p("/webhooks"));
  const [open, setOpen] = useState(false);
  const [url, setUrl] = useState("https://");
  const [events, setEvents] = useState<string[]>([]);
  const [made, setMade] = useState<Webhook | null>(null);
  const [error, setError] = useState<string | null>(null);
  const lead = can(...LEAD);
  const create = () => run(async () => { const h = await api.post<Webhook>(p("/webhooks"), { url, events }); setOpen(false); setMade(h); setError(null); await hooks.reload(); }, setError);
  const act = (work: () => Promise<unknown>, text: string) => run(async () => { await work(); toast(text); await hooks.reload(); }, (e) => toast(e, "crimson"));
  return (
    <div className="space-y-4">
      {made && <Notice tone="gold" title="Copy the signing secret now. It is shown only once."><span className="mt-2 flex flex-wrap items-center gap-2"><code className="rounded-md border border-line bg-void px-3 py-2 break-all text-ink">{made.secret}</code><CopyButton text={made.secret ?? ""} /><Button small variant="ghost" onClick={() => setMade(null)}>Done</Button></span></Notice>}
      <Async resource={hooks}>{(d) => <><Panel flush title="Webhooks" note="AgentOps calls your address when something happens." actions={lead && <Button icon={Plus} onClick={() => setOpen(true)}>Add webhook</Button>}><Table caption="Webhooks" rows={d.items} rowKey={(h) => h.id} empty={<Empty icon={Send} title="No webhooks" />} columns={[{ key: "u", header: "Address", cell: (h) => <code className="text-[13px] break-all">{h.url}</code> }, { key: "e", header: "Events", cell: (h) => <span className="flex flex-wrap gap-1">{h.events.map((e) => <Badge key={e}>{e}</Badge>)}</span> }, { key: "s", header: "Last delivery", cell: (h) => (h.last_status ? `${h.last_status}, ${ago(h.last_attempt_at)}` : <span className="text-mute">None yet</span>) }, { key: "x", header: "Actions", cell: (h) => lead && <span className="flex"><Button small variant="ghost" icon={Send} busy={busy} onClick={() => act(() => api.post(p(`/webhooks/${h.id}/test`)), "Test sent")}>Send test</Button><IconButton label={`Remove ${h.url}`} icon={Trash2} onClick={() => act(() => api.delete(p(`/webhooks/${h.id}`)), "Removed")} /></span> }]} /></Panel>
        <Dialog open={open} onClose={() => setOpen(false)} title="Add a webhook" footer={<><Button onClick={() => setOpen(false)}>Cancel</Button><Button variant="primary" busy={busy} disabled={!events.length} onClick={create}>Add</Button></>}><div className="space-y-4"><Field label="Address" required>{(f) => <Input {...f} type="url" value={url} onChange={(e) => setUrl(e.target.value)} />}</Field><fieldset><legend className="mb-2 text-[13px] font-medium text-soft">Tell it about</legend><div className="space-y-2">{d.events.map((e) => <Checkbox key={e} checked={events.includes(e)} onChange={(v) => setEvents(v ? [...events, e] : events.filter((x) => x !== e))}><code>{e}</code></Checkbox>)}</div></fieldset>{error && <Notice tone="crimson">{error}</Notice>}</div></Dialog></>}</Async>
      <Code title="Check the signature (Python)" text={`import hashlib, hmac, time\n\ndef is_genuine(secret: str, headers, body: bytes) -> bool:\n    stamp = headers["X-AgentOps-Timestamp"]\n    expected = hmac.new(secret.encode(), stamp.encode() + b"." + body, hashlib.sha256).hexdigest()\n    fresh = abs(time.time() - int(stamp)) < 300\n    return fresh and hmac.compare_digest("sha256=" + expected, headers["X-AgentOps-Signature"])`} />
    </div>
  );
}

export default function DeveloperPage() {
  const [f, set] = useQueryState({ tab: "keys" });
  return (
    <>
      <PageHeader title="API and SDK" subtitle="Connect agents that run anywhere" />
      <div className="mb-4"><Tabs label="Developer sections" value={f.tab} onChange={(tab) => set({ tab })} items={[{ id: "keys", label: "Keys and usage" }, { id: "sdk", label: "Python SDK" }, { id: "otel", label: "OpenTelemetry" }, { id: "schema", label: "Event schema" }, { id: "webhooks", label: "Webhooks" }]} /></div>
      {f.tab === "keys" && <Keys />}{f.tab === "sdk" && <Sdk />}{f.tab === "otel" && <OpenTelemetry />}{f.tab === "schema" && <Schema />}{f.tab === "webhooks" && <Webhooks />}
    </>
  );
}
