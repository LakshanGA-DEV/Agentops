"use client";

import { useParams } from "next/navigation";
import { AgentForm } from "@/components/agent-form";
import { PageHeader } from "@/components/shell";
import { Async } from "@/components/ui";
import { useApi } from "@/lib/hooks";
import { useSession } from "@/lib/session";
import type { AgentDetail } from "@/lib/types";

export default function EditAgentPage() {
  const { id } = useParams<{ id: string }>();
  const { p } = useSession();
  const agent = useApi<AgentDetail>(p(`/agents/${id}`));
  return (
    <>
      <PageHeader back={{ href: `/agents/${id}`, label: agent.data?.name ?? "Agent" }} title="Configure agent" subtitle="A changed configuration is saved as a new version. Old versions stay." />
      <Async resource={agent}>{(data) => <AgentForm key={data.current_version_id} agent={data} />}</Async>
    </>
  );
}
