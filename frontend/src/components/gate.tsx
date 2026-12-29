"use client";

import { ShieldCheck } from "lucide-react";
import { useState } from "react";
import { NumberField } from "@/components/inputs";
import { Badge, Button, Code, Field, Notice, Panel, Select, Status } from "@/components/ui";
import { api } from "@/lib/api";
import { duration, money, percent, points } from "@/lib/format";
import { useAction, useApi } from "@/lib/hooks";
import { useSession } from "@/lib/session";
import type { BenchmarkDetail, GateResult } from "@/lib/types";

const NAME: Record<string, string> = { min_success: "Success rate", max_latency_p95_ms: "Latency P95", max_cost_per_run_usd: "Cost per run", max_error_rate: "Runs that end in an error", baseline: "Compared with the baseline" };
const show = (rule: string, v: number | null) => (rule === "max_latency_p95_ms" ? duration(v) : rule === "max_cost_per_run_usd" ? money(v) : rule === "baseline" ? points(v) : percent(v));
const HEAD = { pass: { tone: "mint", title: "Passed" }, fail: { tone: "crimson", title: "Did not pass" }, insufficient: { tone: "gold", title: "Not enough evidence to say" } } as const;

export function GatePanel({ benchmark }: { benchmark: BenchmarkDetail }) {
  const { p } = useSession();
  const { busy, run } = useAction();
  const others = useApi<{ id: string; name: string; status: string; dataset: { content_hash?: string } }[]>(p("/benchmarks"));
  const [success, setSuccess] = useState<number | null>(80);
  const [latency, setLatency] = useState<number | null>(null);
  const [errors, setErrors] = useState<number | null>(null);
  const [baseline, setBaseline] = useState("");
  const [drop, setDrop] = useState<number | null>(0);
  const [result, setResult] = useState<GateResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const rules = {
    ...(success !== null && { min_success: success / 100 }), ...(latency !== null && { max_latency_p95_ms: latency * 1000 }), ...(errors !== null && { max_error_rate: errors / 100 }),
    ...(baseline && { baseline_id: baseline, allowed_drop: (drop ?? 0) / 100 }),
  };
  const check = () => run(async () => { setError(null); setResult(await api.post<GateResult>(p(`/benchmarks/${benchmark.id}/gate`), rules)); }, (e) => { setResult(null); setError(e); });
  const flags = [success !== null && `--min-success ${success / 100}`, latency !== null && `--max-p95-ms ${latency * 1000}`, errors !== null && `--max-error-rate ${errors / 100}`, baseline && `--baseline ${baseline}`, baseline && drop ? `--allowed-drop ${drop / 100}` : ""].filter(Boolean).join(" ");
  const comparable = others.data?.filter((b) => b.id !== benchmark.id && b.status === "completed" && b.dataset.content_hash === benchmark.snapshot.dataset?.content_hash) ?? [];
  const head = result && HEAD[result.verdict];
  return (
    <div className="grid items-start gap-4 xl:grid-cols-[minmax(0,400px)_minmax(0,1fr)]">
      <Panel title="Limits" note="Leave a field empty to skip it">
        <div className="space-y-4">
          <NumberField label="Success rate, at least (%)" min={0} max={100} value={success} onChange={setSuccess} hint="Passes only when the whole 95% interval reaches it" />
          <NumberField label="Latency P95, at most (seconds)" min={0.001} max={86400} value={latency} onChange={setLatency} />
          <NumberField label="Runs that end in an error, at most (%)" min={0} max={100} value={errors} onChange={setErrors} />
          <Field label="Not worse than" hint={comparable.length ? undefined : "Other benchmarks of the same dataset version appear here"}>{(f) => <Select {...f} value={baseline} onChange={(e) => setBaseline(e.target.value)}><option value="">No baseline</option>{comparable.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}</Select>}</Field>
          {baseline && <NumberField label="Accepted drop (percentage points)" min={0} max={100} value={drop} onChange={setDrop} />}
          <Button variant="primary" icon={ShieldCheck} busy={busy} disabled={!Object.keys(rules).length} onClick={check}>Check</Button>
          {error && <Notice tone="crimson">{error}</Notice>}
        </div>
      </Panel>
      <div className="space-y-4">
        {result && head && (
          <Panel title="Result" actions={result.synthetic && <Badge tone="violet">Simulated runs</Badge>}>
            <div className="space-y-4" aria-live="polite">
              <Notice tone={head.tone} title={head.title}>{result.blockers.length ? result.blockers.join(". ") + "." : result.verdict === "insufficient" ? "More tasks or trials would settle it. This is never counted as a pass." : "Every configuration was checked against your limits."}</Notice>
              {result.configurations.map((c) => (
                <section key={c.label} className="rounded-lg border border-line">
                  <h3 className="flex flex-wrap items-center justify-between gap-2 border-b border-line px-4 py-2.5 text-sm font-semibold">{c.label}<Status value={c.verdict} /></h3>
                  <ul>
                    {c.checks.map((x) => (
                      <li key={x.rule} className="flex flex-wrap items-center gap-x-4 gap-y-1 border-b border-line/70 px-4 py-2.5 text-sm last:border-0">
                        <span className="min-w-44 flex-1"><span className="block">{NAME[x.rule] ?? x.rule}</span><span className="block text-[13px] text-mute">{x.note}</span></span>
                        <span className="num text-right"><span className="block font-semibold">{show(x.rule, x.value)}</span><span className="block text-xs text-mute">{x.low !== null && x.low !== undefined && x.high !== null && x.high !== undefined ? `${show(x.rule, x.low)} to ${show(x.rule, x.high)}` : x.rule === "baseline" ? "" : `Limit ${show(x.rule, x.limit)}`}</span></span>
                        <Status value={x.verdict} />
                      </li>
                    ))}
                  </ul>
                </section>
              ))}
            </div>
          </Panel>
        )}
        <Panel title="The same check in your pipeline" note="Needs an API key that may read. To repeat the benchmark with the current agents, it must also be allowed to run.">
          <div className="space-y-3">
            <Code title="Check these results" text={`python -m agentops_sdk gate ${benchmark.id} ${flags}`.trim()} />
            <Code title="Repeat with the current agents, and compare with this benchmark" text={`python -m agentops_sdk gate ${benchmark.id} --rerun --allowed-drop 0.05`} />
            <p className="text-[13px] text-soft">The command ends with 0 for a pass, 1 for a fail, 2 when the evidence is not enough, and 3 when it could not check.</p>
          </div>
        </Panel>
      </div>
    </div>
  );
}
