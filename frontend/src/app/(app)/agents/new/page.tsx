"use client";

import { AgentForm } from "@/components/agent-form";
import { PageHeader } from "@/components/shell";

export default function NewAgentPage() {
  return (
    <>
      <PageHeader back={{ href: "/agents", label: "Agents" }} title="Create an agent" subtitle="Configure it, check it, and try it once before you save" />
      <AgentForm />
    </>
  );
}
