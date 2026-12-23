"use client";

import { useMemo, useState } from "react";
import { Select } from "./ui";

const RANGES: Record<string, string> = { "1": "Last 24 hours", "7": "Last 7 days", "14": "Last 14 days", "30": "Last 30 days", "90": "Last 90 days" };

/** The start and end only move when the range changes, so polling does not turn into new addresses each time. */
export function useRange(days: string) {
  const [mounted] = useState(() => Date.now());
  return useMemo(() => {
    const end = new Date(mounted + 3_600_000); // an hour of slack keeps runs that finish while the page is open
    const start = new Date(end.getTime() - Number(days) * 86_400_000);
    return { start: start.toISOString(), end: end.toISOString() };
  }, [days, mounted]);
}

export function RangePicker({ value, onChange }: { value: string; onChange: (days: string) => void }) {
  return (
    <Select aria-label="Date range" value={value} onChange={(e) => onChange(e.target.value)} className="!w-auto">
      {Object.entries(RANGES).map(([days, label]) => <option key={days} value={days}>{label}</option>)}
    </Select>
  );
}
