"use client";

import { BookText, Plus } from "lucide-react";
import { PageHeader } from "@/components/shell";
import { Async, ButtonLink, Empty, Panel, Table } from "@/components/ui";
import { ago } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import { BUILD, useSession } from "@/lib/session";
import type { PromptRow } from "@/lib/types";

export default function PromptsPage() {
  const { p, can } = useSession();
  const list = useApi<PromptRow[]>(p("/prompts"));
  const add = can(...BUILD) && <ButtonLink variant="primary" icon={Plus} href="/prompts/new">New prompt</ButtonLink>;
  return (
    <>
      <PageHeader title="Prompts" subtitle="Instructions with versions, so you can see what a change did" actions={add} />
      <Async resource={list}>{(rows) => <Panel flush><Table caption="Prompts" rows={rows} rowKey={(x) => x.id} href={(x) => `/prompts/${x.id}`} empty={<Empty icon={BookText} title="No prompts yet" action={add}>Link a prompt version to an agent, and every run records which wording it used.</Empty>} columns={[{ key: "n", header: "Prompt", cell: (x) => <span><span className="block font-medium">{x.name}</span><span className="block text-[13px] text-mute">{x.description}</span></span> }, { key: "v", header: "Version", align: "right", cell: (x) => x.version }, { key: "u", header: "Changed", hide: "sm", cell: (x) => <span className="text-mute">{ago(x.updated_at)}</span> }]} /></Panel>}</Async>
    </>
  );
}
