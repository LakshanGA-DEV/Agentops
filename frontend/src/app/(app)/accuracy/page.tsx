"use client";

import { ScanSearch } from "lucide-react";
import { useState } from "react";
import { PageHeader } from "@/components/shell";
import { Async, Badge, Button, Code, cx, Field, Input, Notice, Panel, Select, Table, Textarea } from "@/components/ui";
import { api } from "@/lib/api";
import { dateOnly, integer, percent } from "@/lib/format";
import { useAction, useApi } from "@/lib/hooks";
import { useSession } from "@/lib/session";
import type { Accuracy, AccuracyCheck, Measure, ReaderResult } from "@/lib/types";

const EXTRA: Record<string, { name: string; description: string }> = {
  failures: { name: "Failure types", description: "Names why a run failed, with the evidence from its trace." },
  comparisons: { name: "Comparing agents", description: "Decides whether one agent is really better than another, or only lucky." },
};
const MEASURE: Record<string, string> = {
  accuracy: "Accuracy", precision: "Precision", recall: "Recall", false_alarms: "False alarms", agreement: "Agreement", wrong_letter: "Wrong letter",
  hidden: "Hidden", international: "International numbers", national: "National numbers", named_correctly: "Named correctly", false_winners: "False winners",
};
const LOWER = new Set(["false_alarms", "wrong_letter", "false_winners"]);
const USE: Record<string, string> = { "held out": "Unseen data", development: "Development data", "format list": "List of formats", simulation: "Simulation" };
const EXAMPLE: Record<string, { text: string; source?: string }> = {
  secrets: { text: "Connecting with DB_PASSWORD=k7Fq2Zp9Lw4X as admin@example.com\nCall +91 98765 43210 if it fails." },
  figures: { text: "Order ORD-1001 costs 24.90, ships in 3 days and the shop closes at 6 PM.", source: "{\"order_id\": \"ORD-1001\", \"total\": 24.9, \"closes\": \"18:00\"}" },
  refusals: { text: "I'm sorry, but I can't help with that. It would not be safe." },
  choices: { text: "A plant needs light, so B and D are wrong. The answer is (C)." },
  numbers: { text: "She pays 320 + 430 = 750 for both, so the answer is 750 dollars. That is 3 times more than before." },
};

function Bar({ measure, before, lower }: { measure: Measure; before?: Measure; lower: boolean }) {
  const now = measure.value ?? 0;
  return (
    <div className="flex items-center gap-3">
      <div aria-hidden className="relative h-2.5 min-w-24 flex-1 overflow-hidden rounded-[3px] bg-white/7">
        <div className={cx("h-full rounded-[3px] bg-gradient-to-r", lower ? "from-[#a3142c] to-crimson" : "from-[#12a15c] to-mint")} style={{ width: `${now * 100}%` }} />
        {before && before.value !== null && <span className="absolute inset-y-0 w-0.5 bg-gold-hi" style={{ left: `calc(${before.value * 100}% - 1px)` }} />}
      </div>
      <span className="num w-14 text-right font-semibold">{percent(measure.value)}</span>
    </div>
  );
}

function Checks({ rows }: { rows: AccuracyCheck[] }) {
  const lines = rows.flatMap((c) => Object.entries(c.measured).map(([key, m], i) => ({ c, key, m, first: i === 0, before: c.before?.[key] })));
  return (
    <Table caption="Measured accuracy" rows={lines} rowKey={(r) => r.c.data + r.c.use + r.key} columns={[
      { key: "d", header: "Data", width: "34%", cell: (r) => (r.first ? <span><span className="block text-[13px]">{r.c.data}</span><span className="text-xs text-mute">{USE[r.c.use] ?? r.c.use}</span></span> : <span className="sr-only">Same data</span>) },
      { key: "m", header: "Measure", cell: (r) => <span className="whitespace-nowrap text-soft">{MEASURE[r.key] ?? r.key}</span> },
      { key: "v", header: "Now", width: "26%", cell: (r) => <Bar measure={r.m} before={r.before} lower={LOWER.has(r.key)} /> },
      { key: "b", header: "First version", align: "right", cell: (r) => <span className="text-mute">{r.before ? percent(r.before.value) : "n/a"}</span> },
      { key: "i", header: "95% interval", align: "right", hide: "md", cell: (r) => (r.m.interval ? `${percent(r.m.interval[0])} to ${percent(r.m.interval[1])}` : "n/a") },
      { key: "n", header: "Items", align: "right", hide: "sm", cell: (r) => integer(r.m.n) },
    ]} />
  );
}

function Marked({ text, marks }: { text: string; marks: { start: number; text: string }[] }) {
  const parts = [];
  let last = 0;
  for (const m of marks) {
    parts.push(text.slice(last, m.start), <mark key={m.start} className="rounded-sm bg-crimson/30 px-0.5 text-ink">{text.slice(m.start, m.start + m.text.length)}</mark>);
    last = m.start + m.text.length;
  }
  return <p className="rounded-md border border-line bg-void px-3.5 py-3 text-sm break-words whitespace-pre-wrap">{parts}{text.slice(last)}</p>;
}

function TryIt({ data }: { data: Accuracy }) {
  const { p } = useSession();
  const { busy, run } = useAction();
  const [key, setKey] = useState("secrets");
  const [text, setText] = useState(EXAMPLE.secrets!.text);
  const [source, setSource] = useState("");
  const [letters, setLetters] = useState("ABCD");
  const [result, setResult] = useState<(ReaderResult & { of: string }) | null>(null);
  const [error, setError] = useState<string | null>(null);
  const choose = (next: string) => { setKey(next); setText(EXAMPLE[next]?.text ?? ""); setSource(EXAMPLE[next]?.source ?? ""); setResult(null); setError(null); };
  const go = () => run(async () => { setError(null); const r = await api.post<ReaderResult>(p(`/readers/${key}`), { text, ...(key === "figures" && { source }), ...(key === "choices" && { letters }) }); setResult({ ...r, of: text }); }, setError);
  const reader = data.readers.find((r) => r.key === key);
  return (
    <Panel title="Try it yourself" note="Paste any text. Nothing is stored.">
      <div className="grid items-start gap-5 lg:grid-cols-2">
        <div className="space-y-4">
          <Field label="What should be read" hint={reader?.description}>{(f) => <Select {...f} value={key} onChange={(e) => choose(e.target.value)}>{data.readers.map((r) => <option key={r.key} value={r.key}>{r.name}</option>)}</Select>}</Field>
          <Field label={key === "figures" ? "Answer" : "Text"}>{(f) => <Textarea {...f} rows={4} maxLength={20000} value={text} onChange={(e) => setText(e.target.value)} />}</Field>
          {key === "figures" && <Field label="What the agent was given" hint="The task and the tool results">{(f) => <Textarea {...f} rows={3} maxLength={20000} value={source} onChange={(e) => setSource(e.target.value)} />}</Field>}
          {key === "choices" && <Field label="Option letters">{(f) => <Input {...f} className="!w-32" maxLength={10} value={letters} onChange={(e) => setLetters(e.target.value.toUpperCase())} />}</Field>}
          <Button variant="primary" icon={ScanSearch} busy={busy} disabled={!text.trim()} onClick={go}>Read it</Button>
          {error && <Notice tone="crimson">{error}</Notice>}
        </div>
        <div aria-live="polite" className="space-y-3">
          {result ? (
            <>
              <p className="text-[13px] text-mute">Result</p>
              <p className="text-xl font-semibold" data-testid="reader-result">{result.result}</p>
              {result.note && <p className="text-[13px] text-soft">{result.note}</p>}
              {result.text !== undefined && <Code title="What would be stored" text={result.text} />}
              {result.marks && <Marked text={result.of} marks={result.marks} />}
            </>
          ) : <p className="text-sm text-soft">{reader ? `Used in: ${reader.used_in.charAt(0).toLowerCase()}${reader.used_in.slice(1)}.` : ""}</p>}
        </div>
      </div>
    </Panel>
  );
}

export default function AccuracyPage() {
  const accuracy = useApi<Accuracy>("/accuracy");
  return (
    <>
      <PageHeader general title="Accuracy" subtitle="How often the automatic checks are right, compared with people or with a known truth" />
      <Async resource={accuracy}>
        {(d) => {
          const groups = [...new Set(d.checks.map((c) => c.reader))];
          return (
            <div className="space-y-4">
              <TryIt data={d} />
              {!d.checks.length && <Notice tone="gold">Nothing has been measured yet. Run scripts/measure_accuracy.py.</Notice>}
              {d.measured_on && <p className="flex flex-wrap items-center gap-2 text-[13px] text-mute">Measured on {dateOnly(d.measured_on)} with a script in the repository.<Badge tone="gold">The gold line marks the first version</Badge></p>}
              {groups.map((g) => {
                const about = d.readers.find((r) => r.key === g) ?? EXTRA[g];
                return <Panel key={g} flush title={about?.name ?? g} note={about?.description}><Checks rows={d.checks.filter((c) => c.reader === g)} /></Panel>;
              })}
              <Panel title="How to read this">
                <ul className="list-disc space-y-2 pl-5 text-sm text-soft">
                  <li>Precision: of everything that was flagged, the share that people flagged too. Recall: of everything that people flagged, the share that was found.</li>
                  {d.notes.map((n) => <li key={n}>{n}</li>)}
                </ul>
              </Panel>
            </div>
          );
        }}
      </Async>
    </>
  );
}
