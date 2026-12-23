import type { ReactNode } from "react";
import { Wordmark } from "@/components/brand";

export default function AuthLayout({ children }: { children: ReactNode }) {
  return (
    <div className="frame min-h-dvh">
      <div className="aurora" aria-hidden />
      <main className="mx-auto flex min-h-dvh max-w-md flex-col justify-center px-6 py-12">
        <div className="mb-9"><Wordmark /></div>
        {children}
      </main>
    </div>
  );
}
