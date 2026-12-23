"use client";

import { ErrorState } from "@/components/ui";

export default function PageError({ reset }: { reset: () => void }) {
  return <div className="panel"><ErrorState text="This page ran into a problem. Your data is safe." retry={reset} /></div>;
}
