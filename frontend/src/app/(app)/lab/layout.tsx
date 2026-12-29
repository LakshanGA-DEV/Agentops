"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import type { ReactNode } from "react";
import { cx, Select } from "@/components/ui";
import { LAB_PAGES } from "@/lib/lab";

export default function LabLayout({ children }: { children: ReactNode }) {
  const path = usePathname();
  const router = useRouter();
  const at = LAB_PAGES.filter((x) => path === x.href || (x.href !== "/lab" && path.startsWith(`${x.href}/`))).at(-1)?.href ?? (path.startsWith("/lab/evaluations") ? "/lab/history" : "/lab");
  return (
    <div className="grid items-start gap-5 2xl:grid-cols-[190px_minmax(0,1fr)]">
      <nav aria-label="Model Intelligence Lab" className="2xl:sticky 2xl:top-5">
        <Select aria-label="Lab page" className="lg:!w-[calc(100%-6.5rem)] 2xl:hidden" value={at} onChange={(e) => router.push(e.target.value)}>{LAB_PAGES.map((x) => <option key={x.href} value={x.href}>{x.label}</option>)}</Select>
        <ul className="hidden space-y-0.5 border-r border-line pr-3 2xl:block">{LAB_PAGES.map((x) => <li key={x.href}><Link href={x.href} aria-current={x.href === at ? "page" : undefined} className={cx("block rounded-md px-3 py-2 text-[13px]", x.href === at ? "bg-gold/12 font-medium text-gold-hi" : "text-soft hover:bg-white/4 hover:text-ink")}>{x.label}</Link></li>)}</ul>
      </nav>
      <div className="min-w-0">{children}</div>
    </div>
  );
}
