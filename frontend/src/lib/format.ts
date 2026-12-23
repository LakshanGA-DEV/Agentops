/** Formatting. Unknown values always read "n/a", never zero, so missing data cannot pass for a measurement. */

export const NA = "n/a";
type Maybe = number | null | undefined;

const known = (v: Maybe): v is number => v !== null && v !== undefined && Number.isFinite(v);

export const percent = (v: Maybe, digits = 1) => (known(v) ? `${(v * 100).toFixed(digits)}%` : NA);

export const integer = (v: Maybe) => (known(v) ? Math.round(v).toLocaleString("en-US") : NA);

export function compact(v: Maybe): string {
  if (!known(v)) return NA;
  if (Math.abs(v) < 10_000) return integer(v);
  return new Intl.NumberFormat("en-US", { notation: "compact", maximumFractionDigits: 1 }).format(v);
}

export function duration(ms: Maybe): string {
  if (!known(ms)) return NA;
  if (ms < 1) return `${ms.toFixed(2)} ms`;
  if (ms < 1000) return `${Math.round(ms)} ms`;
  if (ms < 60_000) return `${(ms / 1000).toFixed(2)} s`;
  const seconds = Math.round(ms / 1000);
  return `${Math.floor(seconds / 60)} min ${seconds % 60} s`;
}

export function money(v: Maybe): string {
  if (!known(v)) return NA;
  if (v === 0) return "$0";
  if (v < 0.01) return `$${v.toPrecision(2)}`.replace(/(\.\d*?[1-9])0+$/, "$1");
  return v.toLocaleString("en-US", { style: "currency", currency: "USD", maximumFractionDigits: v < 1 ? 3 : 2 });
}

/** Difference between two rates in percentage points. */
export const points = (v: Maybe) => (known(v) ? `${v > 0 ? "+" : ""}${(v * 100).toFixed(1)} pp` : NA);

/** Relative change; null when there is no baseline to compare with. */
export function change(now: Maybe, before: Maybe): number | null {
  return known(now) && known(before) && before !== 0 ? (now - before) / before : null;
}

const zone = { value: undefined as string | undefined };
/** Use the project's time zone when it is valid, and the browser's otherwise. */
export function setTimeZone(name: string | undefined) {
  try {
    if (name) new Intl.DateTimeFormat("en-GB", { timeZone: name });
    zone.value = name || undefined;
  } catch {
    zone.value = undefined;
  }
}

const show = (value: string, options: Intl.DateTimeFormatOptions) =>
  new Intl.DateTimeFormat("en-GB", { ...options, timeZone: zone.value }).format(new Date(value));

export const dateTime = (v: string | null | undefined) =>
  v ? show(v, { day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" }) : NA;
export const dateOnly = (v: string | null | undefined) =>
  v ? show(v, { day: "numeric", month: "short", year: "numeric" }) : NA;
export const clock = (v: string) =>
  show(v, { hour: "2-digit", minute: "2-digit", second: "2-digit", fractionalSecondDigits: 3 });
/** "2026-12-23" (a UTC day) as "23 Dec". */
export const dayLabel = (day: string) =>
  new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", timeZone: "UTC" }).format(new Date(day));

export function ago(value: string | null | undefined, now = Date.now()): string {
  if (!value) return "never";
  const seconds = Math.round((now - new Date(value).getTime()) / 1000);
  if (seconds < 0) return dateTime(value);
  if (seconds < 60) return "just now";
  if (seconds < 3600) return `${Math.floor(seconds / 60)} min ago`;
  if (seconds < 86_400) return `${Math.floor(seconds / 3600)} h ago`;
  const days = Math.floor(seconds / 86_400);
  return days < 30 ? `${days} d ago` : dateOnly(value);
}

export function pretty(value: unknown): string {
  if (value === null || value === undefined) return "";
  if (typeof value === "string") {
    if (/^\s*[[{]/.test(value)) {
      try {
        return JSON.stringify(JSON.parse(value), null, 2);
      } catch {
        return value;
      }
    }
    return value;
  }
  return JSON.stringify(value, null, 2);
}

export const title = (key: string) => {
  const text = key.replaceAll("_", " ");
  return text.charAt(0).toUpperCase() + text.slice(1);
};

/** "Chrome on Linux" instead of the browser's long self-description. */
export function browserName(agent: string): string {
  const find = (names: [string, string][]) => names.find(([mark]) => agent.includes(mark))?.[1];
  const browser = find([["Edg/", "Edge"], ["OPR/", "Opera"], ["Firefox/", "Firefox"], ["Chrome/", "Chrome"], ["Safari/", "Safari"]]);
  const system = find([["Android", "Android"], ["iPhone", "iPhone"], ["iPad", "iPad"], ["Windows", "Windows"], ["Mac OS X", "macOS"], ["Linux", "Linux"]]);
  return browser ? `${browser}${system ? ` on ${system}` : ""}` : agent.slice(0, 60) || "Unknown";
}
