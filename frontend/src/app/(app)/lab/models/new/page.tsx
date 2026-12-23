"use client";

import { useRouter } from "next/navigation";
import { ModelForm } from "@/components/model-form";
import { PageHeader } from "@/components/shell";

export default function NewModelPage() {
  const router = useRouter();
  return <><PageHeader back={{ href: "/lab/models", label: "Model registry" }} title="Register a model" subtitle="Record exactly what you will call, so that results can be traced back to it" /><ModelForm onSaved={(m) => router.push(`/lab/models/${m.id}`)} /></>;
}
