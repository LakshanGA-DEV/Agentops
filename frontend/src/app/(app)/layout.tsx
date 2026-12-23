"use client";

import { Suspense, type ReactNode } from "react";
import { Mark } from "@/components/brand";
import { Shell } from "@/components/shell";
import { ErrorState } from "@/components/ui";
import { SessionProvider } from "@/lib/session";

function Loading({ error }: { error: string | null }) {
  return (
    <div className="grid min-h-dvh place-items-center p-6">
      {error ? <div className="panel"><ErrorState text={error} retry={() => window.location.reload()} /></div>
        : <div role="status" aria-label="Loading AgentOps"><Mark className="animate-pulse-dot h-12 w-[60px]" /></div>}
    </div>
  );
}

export default function AppLayout({ children }: { children: ReactNode }) {
  return (
    <Suspense fallback={<Loading error={null} />}>
      <SessionProvider fallback={(error) => <Loading error={error} />}><Shell>{children}</Shell></SessionProvider>
    </Suspense>
  );
}
