import type { Span } from "./types";

export interface TraceRow { span: Span; depth: number; children: number; left: number; width: number }

/** Order spans as a tree and place each on the run's time axis (0 to 1). Orphans are kept as roots, never dropped. */
export function layoutSpans(spans: Span[], runStart: string, runMs: number | null): { rows: TraceRow[]; total: number } {
  const known = new Set(spans.map((s) => s.span_id));
  const children = new Map<string, Span[]>();
  for (const span of spans) {
    const parent = span.parent_span_id && known.has(span.parent_span_id) && span.parent_span_id !== span.span_id ? span.parent_span_id : "";
    children.set(parent, [...(children.get(parent) ?? []), span]);
  }
  const begin = new Date(runStart).getTime();
  const offset = (s: Span) => Math.max(0, new Date(s.started_at).getTime() - begin);
  const total = Math.max(runMs ?? 0, ...spans.map((s) => offset(s) + (s.duration_ms ?? 0)), 1);
  const rows: TraceRow[] = [];
  const seen = new Set<string>();
  const walk = (parent: string, depth: number) => {
    for (const span of children.get(parent) ?? []) {
      if (seen.has(span.span_id)) continue;
      seen.add(span.span_id);
      rows.push({ span, depth, children: children.get(span.span_id)?.length ?? 0, left: offset(span) / total, width: (span.duration_ms ?? 0) / total });
      walk(span.span_id, depth + 1);
    }
  };
  walk("", 0);
  // Two spans that name each other as parent are reachable from no root.
  for (const span of spans) if (!seen.has(span.span_id)) rows.push({ span, depth: 0, children: 0, left: offset(span) / total, width: (span.duration_ms ?? 0) / total });
  return { rows, total };
}
