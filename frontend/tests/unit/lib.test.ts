import { afterEach, describe, expect, it, vi } from "vitest";
import { api, ApiError, query } from "@/lib/api";
import { diffLines } from "@/lib/diff";
import { ago, browserName, change, duration, integer, money, NA, percent, points, pretty, title } from "@/lib/format";
import { CATEGORY, LAB_PAGES } from "@/lib/lab";
import { safeNext } from "@/lib/paths";
import { layoutSpans } from "@/lib/trace";
import type { Span } from "@/lib/types";

describe("numbers", () => {
  it("shows a missing value as missing, never as zero", () => {
    for (const show of [percent, integer, duration, money, points]) {
      expect(show(null)).toBe(NA);
      expect(show(undefined)).toBe(NA);
      expect(show(Number.NaN)).toBe(NA);
    }
    expect(percent(0)).toBe("0.0%");
    expect(change(5, null)).toBeNull();
    expect(change(5, 0)).toBeNull();
  });
  it("keeps small costs visible", () => {
    expect(money(0.0000046)).not.toBe("$0.00");
    expect(money(1.5)).toBe("$1.50");
  });
  it("signs differences", () => {
    expect(points(0.031)).toBe("+3.1 pp");
    expect(points(-0.031)).toBe("-3.1 pp");
  });
  it("picks a readable time unit", () => {
    expect(duration(250)).toBe("250 ms");
    expect(duration(1330)).toBe("1.33 s");
  });
});

describe("text", () => {
  it("prints values without inventing any", () => {
    expect(pretty(null)).toBe("");
    expect(pretty("plain")).toBe("plain");
    expect(JSON.parse(pretty({ a: 1 }))).toEqual({ a: 1 });
    expect(title("long_context")).toBe("Long context");
    expect(ago(null)).not.toContain("NaN");
  });
  it("names common browsers", () => {
    expect(browserName("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Safari/605.1.15")).toBe("Safari on macOS");
    expect(browserName("Python-urllib/3.13")).toBe("Python-urllib/3.13");
    expect(browserName("")).toBe("Unknown");
  });
});

describe("safeNext", () => {
  it("allows paths on this site", () => expect(safeNext("/traces?status=failed")).toBe("/traces?status=failed"));
  it.each(["https://evil.example", "//evil.example", "/\\evil.example", "/\t/evil.example", "/\n/evil.example", "javascript:alert(1)", "", null])("refuses %j", (value) => {
    expect(safeNext(value)).toBe("/overview");
  });
});

describe("diffLines", () => {
  it("rebuilds both texts", () => {
    const a = "one\ntwo\nthree";
    const b = "one\n2\nthree\nfour";
    const lines = diffLines(a, b);
    expect(lines.filter((l) => l.kind !== "added").map((l) => l.text).join("\n")).toBe(a);
    expect(lines.filter((l) => l.kind !== "removed").map((l) => l.text).join("\n")).toBe(b);
    expect(lines.filter((l) => l.kind === "same")).toHaveLength(2);
  });
});

describe("layoutSpans", () => {
  const span = (id: string, parent: string | null, at: number, ms: number | null) => ({ span_id: id, parent_span_id: parent, started_at: new Date(at).toISOString(), duration_ms: ms }) as Span;
  it("nests children and places them on the time axis", () => {
    const { rows, total } = layoutSpans([span("a", null, 0, 100), span("b", "a", 50, 50)], new Date(0).toISOString(), 100);
    expect(total).toBe(100);
    expect(rows.map((r) => [r.span.span_id, r.depth, r.left, r.width])).toEqual([["a", 0, 0, 1], ["b", 1, 0.5, 0.5]]);
  });
  it("never loses a span: orphans, cycles and self-parents stay visible", () => {
    const spans = [span("orphan", "gone", 0, 1), span("x", "y", 0, 1), span("y", "x", 0, 1), span("self", "self", 0, null)];
    expect(layoutSpans(spans, new Date(0).toISOString(), null).rows.map((r) => r.span.span_id).sort()).toEqual(["orphan", "self", "x", "y"]);
  });
});

describe("api", () => {
  afterEach(() => vi.unstubAllGlobals());
  it("leaves empty filters out of the address", () => expect(query({ a: "", b: null, c: 0, d: "x y" })).toBe("?c=0&d=x+y"));
  it("sends the CSRF header and passes the server's message on", async () => {
    const call = vi.fn(async () => new Response(JSON.stringify({ error: { code: "conflict", message: "Already there", details: { id: 1 } } }), { status: 409 }));
    vi.stubGlobal("fetch", call);
    await expect(api.post("/x", {})).rejects.toMatchObject({ status: 409, code: "conflict", message: "Already there" });
    expect((call.mock.calls[0] as unknown as [string, RequestInit])[1].headers).toMatchObject({ "X-AgentOps-CSRF": "1" });
  });
  it("explains a server that is down", async () => {
    vi.stubGlobal("fetch", async () => { throw new TypeError("failed"); });
    const problem = await api.get("/x").catch((e: unknown) => e);
    expect(problem).toBeInstanceOf(ApiError);
    expect((problem as ApiError).message).toMatch(/cannot be reached/);
  });
});

it("gives every lab category a page in the navigation", () => {
  for (const key of Object.keys(CATEGORY)) expect(LAB_PAGES.some((x) => x.href === `/lab/${key}`)).toBe(true);
});
