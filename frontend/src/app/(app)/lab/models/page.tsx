"use client";

import { BrainCircuit, Plus } from "lucide-react";
import { PageHeader } from "@/components/shell";
import { Async, Badge, ButtonLink, Empty, Panel, Status, SyntheticBadge, Table } from "@/components/ui";
import { ago, integer, title } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import { BUILD, useSession } from "@/lib/session";
import type { LabModel } from "@/lib/types";

export default function ModelRegistryPage() {
  const { p, can } = useSession();
  const models = useApi<LabModel[]>(p("/lab/models"));
  const add = can(...BUILD) && <ButtonLink variant="primary" icon={Plus} href="/lab/models/new">Register a model</ButtonLink>;
  return (
    <>
      <PageHeader title="Model registry" subtitle="The exact models and settings you evaluate" actions={add} />
      <Async resource={models}>{(rows) => <Panel flush><Table caption="Registered models" rows={rows} rowKey={(m) => m.id} href={(m) => `/lab/models/${m.id}`} empty={<Empty icon={BrainCircuit} title="No models yet" action={add} />} columns={[
        { key: "n", header: "Model", cell: (m) => <span><span className="flex items-center gap-2 font-medium">{m.name}{m.adapter.synthetic && <SyntheticBadge />}{!m.active && <Badge>Inactive</Badge>}</span><code className="text-[13px] text-mute">{m.provider} / {m.model}</code></span> },
        { key: "v", header: "Version", hide: "sm", cell: (m) => m.version_label || <span className="text-mute">Not given</span> }, { key: "d", header: "Runs on", hide: "md", cell: (m) => ({ api: "Provider's API", local: "Own hardware", synthetic: "Simulator" })[m.deployment] },
        { key: "m", header: "Input", hide: "lg", cell: (m) => m.modalities.map(title).join(", ") }, { key: "c", header: "Context", align: "right", hide: "lg", cell: (m) => integer(m.context_window) }, { key: "s", header: "Connection", cell: (m) => <Status value={m.adapter.synthetic ? "connected" : m.status} /> },
        { key: "e", header: "Evaluations", align: "right", cell: (m) => m.evaluations }, { key: "l", header: "Last", hide: "md", cell: (m) => <span className="text-mute">{ago(m.last_evaluated_at)}</span> },
      ]} /></Panel>}</Async>
    </>
  );
}
