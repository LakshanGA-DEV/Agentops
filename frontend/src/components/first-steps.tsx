"use client";

import { Check } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { Button, cx, Panel } from "@/components/ui";
import { query } from "@/lib/api";
import { useApi } from "@/lib/hooks";
import { BUILD, useSession } from "@/lib/session";

const key = (project: string) => `agentops-first-steps-${project}`;
const read = (project: string) => { try { return localStorage.getItem(key(project)) === "hidden"; } catch { return false; } };

/** What a new project still needs. It disappears when everything is done, or when someone hides it. */
export function FirstSteps() {
  const { p, project, can } = useSession();
  const [hidden, setHidden] = useState(() => read(project.id));
  const show = !hidden && !project.is_demo && can(...BUILD);
  const agents = useApi<unknown[]>(show ? p("/agents") : null);
  const runs = useApi<{ total: number }>(show ? p("/runs" + query({ limit: 1 })) : null);
  const datasets = useApi<{ items: unknown[] }>(show ? p("/datasets") : null);
  const benchmarks = useApi<unknown[]>(show ? p("/benchmarks") : null);
  const scans = useApi<unknown[]>(show ? p("/security/scans") : null);
  if (!show || !agents.data || !runs.data || !datasets.data || !benchmarks.data || !scans.data) return null;
  const steps = [
    { label: "Create an agent", href: "/agents/new", done: agents.data.length > 0 },
    { label: "Run it once", href: "/agents", done: runs.data.total > 0 },
    { label: "Add a dataset", href: "/datasets", done: datasets.data.items.length > 0 },
    { label: "Run a benchmark", href: "/benchmarks/new", done: benchmarks.data.length > 0 },
    { label: "Run the security tests", href: "/security", done: scans.data.length > 0 },
  ];
  const done = steps.filter((s) => s.done).length;
  if (done === steps.length) return null;
  const next = steps.findIndex((s) => !s.done);
  const hide = () => { try { localStorage.setItem(key(project.id), "hidden"); } catch { /* it then shows again next time */ } setHidden(true); };
  return (
    <Panel title="First steps" note={`${done} of ${steps.length} done`} actions={<><Link href="/guide" className="rounded-sm text-[13px] text-gold-hi hover:underline">Open the guide</Link><Button small variant="ghost" onClick={hide}>Hide</Button></>}>
      <ol className="grid gap-2 sm:grid-cols-2 xl:grid-cols-5">
        {steps.map((s, i) => (
          <li key={s.label}>
            <Link href={s.href} className={cx("flex h-full items-center gap-3 rounded-lg border px-3.5 py-3 text-sm hover:border-line-strong", i === next ? "border-gold/60 bg-gold/8" : "border-line")}>
              <span className={cx("num grid size-6 shrink-0 place-items-center rounded-full text-xs font-semibold", s.done ? "bg-mint/20 text-mint" : i === next ? "bg-gold text-[#1c1202]" : "bg-white/8 text-soft")}>{s.done ? <Check className="size-3.5" aria-hidden /> : i + 1}</span>
              <span className={cx(s.done && "text-mute")}>{s.label}{s.done && <span className="sr-only">, done</span>}</span>
            </Link>
          </li>
        ))}
      </ol>
    </Panel>
  );
}
