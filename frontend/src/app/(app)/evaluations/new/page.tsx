"use client";

import { EvaluatorForm } from "@/components/evaluator-form";
import { PageHeader } from "@/components/shell";

export default function NewEvaluatorPage() {
  return <><PageHeader back={{ href: "/evaluations?tab=evaluators", label: "Evaluations" }} title="Create an evaluator" subtitle="Choose a check, set it up, and test it on real data" /><EvaluatorForm /></>;
}
