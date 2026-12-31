import { Badge, Fact, Panel, type Tone } from "@/components/ui";
import { dateTime } from "@/lib/format";
import type { Provenance } from "@/lib/types";

const TONE: Record<Provenance["verdict"], Tone> = { PASS: "mint", WARNING: "gold", BLOCK: "crimson" };
export const Verdict = ({ value }: { value: Provenance["verdict"] }) => <Badge tone={TONE[value]} dot>{value}</Badge>;

/** The outside dataset version behind these cases, and what its quality gate said. */
export function ProvenancePanel({ value }: { value: Provenance }) {
  return (
    <Panel title="Where this data comes from" note="Stored when the cases arrived. Editing the cases makes a new version without a verdict.">
      <dl className="grid grid-cols-2 gap-4 text-sm lg:grid-cols-4">
        <Fact label="Dataset">{value.source_url ? <a className="text-gold-hi underline underline-offset-4" href={value.source_url} target="_blank" rel="noreferrer">{value.dataset_id}</a> : value.dataset_id}</Fact>
        <Fact label="Version">{value.version}</Fact>
        <Fact label="Verdict"><Verdict value={value.verdict} />{value.quality_score !== null && <span className="ml-2 text-mute">score {value.quality_score.toFixed(1)}</span>}</Fact>
        <Fact label="Checked">{value.checked_at ? dateTime(value.checked_at) : "Not recorded"}{value.checked_by && <span className="block text-mute">by {value.checked_by}</span>}</Fact>
        <Fact label="File hash"><code className="text-xs" title={value.sha256}>{value.sha256.slice(0, 16)}</code></Fact>
        {value.trail_url && <Fact label="Trail"><a className="text-gold-hi underline underline-offset-4" href={value.trail_url} target="_blank" rel="noreferrer">Open the trail</a></Fact>}
      </dl>
      {value.findings.length > 0 && <ul className="mt-4 list-disc space-y-1 pl-5 text-[13px] text-soft">{value.findings.map((x) => <li key={x}>{x}</li>)}</ul>}
    </Panel>
  );
}
