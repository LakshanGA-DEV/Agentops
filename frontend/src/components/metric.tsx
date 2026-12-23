import { ArrowDownRight, ArrowUpRight, Minus } from "lucide-react";
import type { ReactNode } from "react";
import { cx, type Icon, type Tone } from "./ui";

const LOOK: Record<Tone, { card: string; icon: string }> = {
  azure: { card: "border-azure/45 from-azure/16", icon: "border-azure/50 bg-azure/15 text-azure" },
  mint: { card: "border-mint/40 from-mint/14", icon: "border-mint/45 bg-mint/12 text-mint" },
  crimson: { card: "border-crimson/50 from-crimson/18", icon: "border-crimson/50 bg-crimson/15 text-crimson" },
  gold: { card: "border-gold/50 from-gold/16", icon: "border-gold/50 bg-gold/15 text-gold" },
  ember: { card: "border-ember/50 from-ember/16", icon: "border-ember/50 bg-ember/15 text-ember" },
  violet: { card: "border-violet/45 from-violet/16", icon: "border-violet/50 bg-violet/15 text-violet" },
  rose: { card: "border-rose/45 from-rose/16", icon: "border-rose/50 bg-rose/15 text-rose" },
  slate: { card: "border-line-strong from-white/5", icon: "border-line-strong bg-white/5 text-soft" },
};

/** `delta` is already formatted; `good` says whether that direction is an improvement. */
export function MetricCard({ label, value, tone, icon: Glyph, delta, good, note }: {
  label: string; value: string; tone: Tone; icon: Icon; delta?: string | null; good?: boolean | null; note?: ReactNode;
}) {
  const Arrow = !delta || delta.startsWith("0") ? Minus : delta.startsWith("-") ? ArrowDownRight : ArrowUpRight;
  return (
    <div className={cx("flex min-w-0 items-center gap-3 rounded-lg border bg-gradient-to-br to-transparent to-65% px-3.5 py-3", LOOK[tone].card)}>
      <span className={cx("grid size-10 shrink-0 place-items-center rounded-full border", LOOK[tone].icon)}><Glyph className="size-5" aria-hidden /></span>
      <div className="min-w-0">
        <p className="truncate text-[13px] text-soft">{label}</p>
        <p className="num truncate text-[21px] leading-tight font-semibold" title={value}>{value}</p>
        {delta ? (
          <p className={cx("num flex items-center gap-1 text-[13px]", good === true ? "text-mint" : good === false ? "text-[#ff7484]" : "text-soft")}><Arrow className="size-3.5" aria-hidden />{delta}<span className="sr-only"> compared with the previous period</span></p>
        ) : note ? <p className="truncate text-[13px] text-mute">{note}</p> : null}
      </div>
    </div>
  );
}
