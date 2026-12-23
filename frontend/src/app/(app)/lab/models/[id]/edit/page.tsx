"use client";

import { useParams, useRouter } from "next/navigation";
import { ModelForm } from "@/components/model-form";
import { PageHeader } from "@/components/shell";
import { Async } from "@/components/ui";
import { useApi } from "@/lib/hooks";
import { useSession } from "@/lib/session";
import type { LabModel } from "@/lib/types";

export default function EditModelPage() {
  const { id } = useParams<{ id: string }>();
  const { p } = useSession();
  const router = useRouter();
  const model = useApi<LabModel>(p(`/lab/models/${id}`));
  return <><PageHeader back={{ href: `/lab/models/${id}`, label: model.data?.name ?? "Model" }} title="Edit model" /><Async resource={model}>{(d) => <ModelForm model={d} onSaved={() => router.push(`/lab/models/${id}`)} />}</Async></>;
}
