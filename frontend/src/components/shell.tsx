"use client";

import {
  BarChart3, Bell, Blocks, BookText, ChevronsUpDown, Code2, Cpu, Database, FlaskConical, House, LockKeyhole, LogOut, Menu,
  Route, Search, Settings, ShieldCheck, SquareActivity, UserRound, UsersRound, X, BadgeCheck, Plus, BrainCircuit, CircleHelp, Target,
} from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { api, query } from "@/lib/api";
import { ago, integer } from "@/lib/format";
import { useApi, useDebounced } from "@/lib/hooks";
import { LEAD, useSession } from "@/lib/session";
import type { AgentRow, RunRow } from "@/lib/types";
import { Mark, Wordmark } from "./brand";
import { LAB_PAGES } from "@/lib/lab";
import { cx, Dialog, IconButton, SyntheticBadge, type Icon } from "./ui";

interface NavItem { href: string; label: string; icon: Icon }

/** The twelve sections of the reference design, in its order. */
const PRIMARY: NavItem[] = [
  { href: "/overview", label: "Overview", icon: House },
  { href: "/agents", label: "Agents", icon: UserRound },
  { href: "/traces", label: "Traces", icon: Route },
  { href: "/evaluations", label: "Evaluations", icon: BadgeCheck },
  { href: "/benchmarks", label: "Benchmarks", icon: SquareActivity },
  { href: "/security", label: "Security Tests", icon: ShieldCheck },
  { href: "/datasets", label: "Datasets", icon: Database },
  { href: "/experiments", label: "Experiments", icon: FlaskConical },
  { href: "/approvals", label: "Approvals", icon: LockKeyhole },
  { href: "/analytics", label: "Analytics", icon: BarChart3 },
  { href: "/integrations", label: "Integrations", icon: Blocks },
  { href: "/settings", label: "Settings", icon: Settings },
];
const LAB: NavItem[] = [{ href: "/lab", label: "Model Intelligence Lab", icon: BrainCircuit }];
const SECONDARY: NavItem[] = [
  { href: "/models", label: "Models", icon: Cpu },
  { href: "/prompts", label: "Prompts", icon: BookText },
  { href: "/developer", label: "API and SDK", icon: Code2 },
  { href: "/team", label: "Team", icon: UsersRound },
  { href: "/accuracy", label: "Accuracy", icon: Target },
  { href: "/guide", label: "Guide", icon: CircleHelp },
];
/** Pages that are reached from another page, but can be searched for. */
const FINDABLE: NavItem[] = [{ href: "/traces/compare", label: "Compare two runs", icon: Route }];

function NavLinks({ onNavigate, pending }: { onNavigate?: () => void; pending: number }) {
  const pathname = usePathname();
  const group = (items: NavItem[]) => items.map(({ href, label, icon: Glyph }) => {
    const active = pathname === href || pathname.startsWith(href + "/");
    return (
      <Link key={href} href={href} onClick={onNavigate} aria-current={active ? "page" : undefined}
        className={cx("flex items-center gap-3 rounded-md border px-3 py-[6px] text-[14px] transition-[background,border-color,box-shadow] duration-200",
          active ? "border-crimson bg-gradient-to-r from-[#7a0f28] to-crimson-deep text-white shadow-crimson" : "border-transparent text-soft hover:bg-white/5 hover:text-ink")}>
        <Glyph className="size-[18px]" aria-hidden />
        <span className="flex-1 whitespace-nowrap">{label}</span>
        {href === "/approvals" && pending > 0 && <span className="num rounded-full bg-gold px-1.5 text-[11px] font-semibold text-[#1c1202]"><span className="sr-only">Pending: </span>{pending}</span>}
      </Link>
    );
  });
  return (
    <nav aria-label="Main" className="flex-1 overflow-y-auto px-3 pb-3">
      <div className="space-y-0.5">{group(PRIMARY)}</div>
      <div className="mt-2.5 space-y-0.5 border-t border-line pt-2.5">{group(LAB)}</div>
      <div className="mt-2.5 space-y-0.5 border-t border-line pt-2.5">{group(SECONDARY)}</div>
    </nav>
  );
}

function ProjectSwitcher() {
  const { user, project, workspace, role, selectProject, signOut } = useSession();
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const close = (event: Event) => {
      if (event instanceof KeyboardEvent ? event.key === "Escape" : !ref.current?.contains(event.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", close);
    return () => {
      document.removeEventListener("mousedown", close);
      document.removeEventListener("keydown", close);
    };
  }, [open]);
  return (
    <div ref={ref} className="relative m-3 mt-0">
      {open && (
        <div className="animate-rise absolute inset-x-0 bottom-full mb-2 rounded-lg border border-line-strong bg-raised p-1.5 shadow-dialog">
          <p className="px-2.5 pt-1.5 pb-1 text-[13px] text-mute">{workspace.name}</p>
          <div className="max-h-56 overflow-y-auto">
            {workspace.projects.map((x) => (
              <button key={x.id} type="button" aria-pressed={x.id === project.id} onClick={() => { setOpen(false); selectProject(x.id); }}
                className={cx("flex w-full items-center gap-2 rounded-md px-2.5 py-2 text-left text-[13px] hover:bg-white/6", x.id === project.id && "bg-gold/10 text-gold-hi")}>
                <span className="min-w-0 flex-1 truncate">{x.name}</span>
              </button>
            ))}
          </div>
          <div className="mt-1 border-t border-line pt-1">
            {LEAD.includes(role) && <Link href="/onboarding?new=1" className="flex items-center gap-2 rounded-md px-2.5 py-2 text-[13px] hover:bg-white/6"><Plus className="size-4" aria-hidden />New project</Link>}
            <button type="button" onClick={() => void signOut()} className="flex w-full items-center gap-2 rounded-md px-2.5 py-2 text-left text-[13px] hover:bg-white/6"><LogOut className="size-4" aria-hidden />Sign out</button>
          </div>
        </div>
      )}
      <button type="button" aria-expanded={open} onClick={() => setOpen(!open)}
        className="flex w-full items-center gap-3 rounded-lg border border-line bg-raised px-3 py-2.5 text-left hover:border-line-strong">
        <span className="grid size-9 shrink-0 place-items-center rounded-full border border-rose/60 bg-rose/10 text-rose"><UserRound className="size-[18px]" aria-hidden /></span>
        <span className="min-w-0 flex-1">
          <span className="block truncate text-sm font-medium">{user.name}</span>
          <span className="block truncate text-xs text-mute">{project.name}</span>
          <span className="sr-only">Switch project or sign out</span>
        </span>
        <ChevronsUpDown className="size-4 text-mute" aria-hidden />
      </button>
    </div>
  );
}

interface Feed { unread: number; items: { id: string; title: string; link: string; kind: string; read: boolean; created_at: string }[] }

function Notifications() {
  const { p } = useSession();
  const feed = useApi<Feed>(p("/notifications"), 20_000);
  const [open, setOpen] = useState(false);
  const unread = feed.data?.unread ?? 0;
  const close = async () => {
    setOpen(false);
    if (unread) {
      await api.post(p("/notifications/read")).catch(() => undefined);
      void feed.reload();
    }
  };
  return (
    <>
      <span className="relative">
        <IconButton label={unread ? `Notifications, ${unread} unread` : "Notifications"} icon={Bell} onClick={() => setOpen(true)} />
        {unread > 0 && <span aria-hidden className="absolute top-1.5 right-1.5 size-2.5 rounded-full border-2 border-void bg-crimson" />}
      </span>
      <Dialog open={open} onClose={() => void close()} title="Notifications" side>
        {!feed.data?.items.length ? <p className="py-10 text-center text-sm text-soft">Nothing yet. Failed runs, findings and approval requests will show up here.</p> : (
          <ul className="-mx-2 space-y-1">
            {feed.data.items.map((n) => (
              <li key={n.id}>
                <Link href={n.link || "/overview"} onClick={() => void close()} className="flex gap-3 rounded-md px-2 py-2.5 hover:bg-white/5">
                  <span aria-hidden className={cx("mt-1.5 size-2 shrink-0 rounded-full", n.read ? "bg-line-strong" : "bg-crimson")} />
                  <span className="min-w-0"><span className="block text-sm break-words">{n.title}</span><span className="text-xs text-mute">{ago(n.created_at)}</span></span>
                </Link>
              </li>
            ))}
          </ul>
        )}
      </Dialog>
    </>
  );
}

function CommandPalette({ open, onClose }: { open: boolean; onClose: () => void }) {
  const { p } = useSession();
  const router = useRouter();
  const [text, setText] = useState("");
  const [index, setIndex] = useState(0);
  const term = useDebounced(text.trim(), 180);
  const agents = useApi<AgentRow[]>(open ? p("/agents") : null);
  const runs = useApi<{ items: RunRow[] }>(open && term.length > 1 ? p("/runs" + query({ q: term, limit: 6 })) : null);
  const results = useMemo(() => {
    const needle = text.trim().toLowerCase();
    const pages = [...PRIMARY, ...LAB, ...LAB_PAGES.map((x) => ({ ...x, icon: BrainCircuit })), ...SECONDARY, ...FINDABLE].filter((n) => n.label.toLowerCase().includes(needle)).map((n) => ({ href: n.href, label: n.label, detail: "Page" }));
    const found = (agents.data ?? []).filter((a) => needle && a.name.toLowerCase().includes(needle)).map((a) => ({ href: `/agents/${a.id}`, label: a.name, detail: "Agent" }));
    const matches = (needle ? runs.data?.items ?? [] : []).map((r) => ({ href: `/traces/${r.id}`, label: `Run #${r.number}: ${r.preview ?? ""}`, detail: r.agent_name }));
    return [...found, ...matches, ...pages].slice(0, 14);
  }, [text, agents.data, runs.data]);
  const safe = Math.min(index, Math.max(0, results.length - 1));
  const go = (href: string) => {
    onClose();
    setText("");
    router.push(href);
  };
  return (
    <Dialog open={open} onClose={onClose} title="Search">
      <input autoFocus role="combobox" aria-expanded aria-controls="palette-results" aria-activedescendant={results.length ? `palette-${safe}` : undefined}
        aria-label="Search pages, agents and runs" placeholder="Page, agent, run number or text in a run" value={text} className="field"
        onChange={(e) => { setText(e.target.value); setIndex(0); }}
        onKeyDown={(e) => {
          if (e.key === "ArrowDown") { e.preventDefault(); setIndex(Math.min(safe + 1, results.length - 1)); }
          if (e.key === "ArrowUp") { e.preventDefault(); setIndex(Math.max(safe - 1, 0)); }
          if (e.key === "Enter" && results[safe]) go(results[safe].href);
        }} />
      <ul id="palette-results" role="listbox" aria-label="Results" className="mt-3 max-h-80 overflow-y-auto">
        {results.map((r, i) => (
          <li key={r.href + r.label} id={`palette-${i}`} role="option" aria-selected={i === safe} onMouseEnter={() => setIndex(i)} onClick={() => go(r.href)}
            className={cx("flex cursor-pointer items-center justify-between gap-4 rounded-md px-3 py-2 text-sm", i === safe && "bg-crimson/20")}>
            <span className="truncate">{r.label}</span><span className="shrink-0 text-xs text-mute">{r.detail}</span>
          </li>
        ))}
        {!results.length && <li className="px-3 py-6 text-center text-sm text-soft">No match for &ldquo;{text}&rdquo;</li>}
      </ul>
    </Dialog>
  );
}

export function Shell({ children }: { children: ReactNode }) {
  const { project, p } = useSession();
  const pathname = usePathname();
  const [menu, setMenu] = useState(false);
  const [palette, setPalette] = useState(false);
  const approvals = useApi<{ counts: Record<string, number> }>(p("/approvals?status=pending"), 15_000);
  const pending = approvals.data?.counts.pending ?? 0;

  useEffect(() => {
    const listen = (event: globalThis.KeyboardEvent) => {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        setPalette((v) => !v);
      }
    };
    window.addEventListener("keydown", listen);
    return () => window.removeEventListener("keydown", listen);
  }, []);

  return (
    <div className="frame min-h-dvh">
      <div className="aurora" aria-hidden />
      <a href="#content" className="sr-only z-80 rounded-md bg-gold px-4 py-2 text-[#1c1202] focus:not-sr-only focus:fixed focus:top-4 focus:left-4">Skip to content</a>
      <aside className="fixed inset-y-0 left-0 z-40 hidden w-[232px] flex-col border-r border-line bg-rail/90 pt-2 pb-1.5 pl-1.5 lg:flex">
        <Link href="/overview" className="mx-4 mt-3 mb-4 block rounded-md"><Wordmark /></Link>
        <NavLinks pending={pending} />
        <ProjectSwitcher />
      </aside>
      {menu && (
        <div className="fixed inset-0 z-50 lg:hidden">
          <button type="button" aria-label="Close menu" className="absolute inset-0 bg-black/70" onClick={() => setMenu(false)} />
          <div role="dialog" aria-modal="true" aria-label="Menu" className="animate-rise relative flex h-full w-[272px] flex-col border-r border-line bg-rail pt-4">
            <div className="mx-4 mb-4 flex items-center justify-between"><Wordmark /><IconButton label="Close menu" icon={X} onClick={() => setMenu(false)} autoFocus /></div>
            <NavLinks pending={pending} onNavigate={() => setMenu(false)} />
            <ProjectSwitcher />
          </div>
        </div>
      )}
      <div className="lg:pl-[232px]">
        <div className="sticky top-0 z-30 flex items-center justify-between border-b border-line bg-void/90 px-4 py-2.5 pt-4 backdrop-blur-sm lg:hidden">
          <IconButton label="Open menu" icon={Menu} onClick={() => setMenu(true)} />
          <Mark className="h-7 w-9" />
          <span className="flex"><IconButton label="Search" icon={Search} onClick={() => setPalette(true)} /><Notifications /></span>
        </div>
        <div className="fixed top-6 right-8 z-20 hidden gap-1 lg:flex">
          <IconButton label="Search (Ctrl K)" icon={Search} onClick={() => setPalette(true)} />
          <Notifications />
        </div>
        <main id="content" tabIndex={-1} key={pathname} className="animate-rise mx-auto max-w-[1560px] px-4 pt-5 pb-14 outline-none sm:px-7 lg:pt-7">
          {children}
        </main>
      </div>
      <CommandPalette open={palette} onClose={() => setPalette(false)} />
      <span className="sr-only" aria-live="polite">{pending ? `${integer(pending)} approvals pending in ${project.name}` : ""}</span>
    </div>
  );
}

/** ``general`` is for pages that say nothing about the project's own data. */
export function PageHeader({ title, subtitle, actions, back, general }: {
  title: ReactNode; subtitle?: ReactNode; actions?: ReactNode; back?: { href: string; label: string }; general?: boolean;
}) {
  const { project } = useSession();
  return (
    <header className="mb-5 flex flex-wrap items-end justify-between gap-x-6 gap-y-3 lg:pr-24">
      <div className="min-w-0">
        {back && (
          <nav aria-label="Breadcrumb" className="mb-1.5 text-[13px] text-mute">
            <Link href={back.href} className="rounded-sm hover:text-gold-hi">{back.label}</Link><span aria-hidden className="mx-2">/</span>
          </nav>
        )}
        <h1 className="flex flex-wrap items-center gap-3 text-[25px] leading-tight font-semibold">{title}{project.is_demo && !general && <SyntheticBadge />}</h1>
        {subtitle && <p className="mt-1 text-[15px] text-soft">{subtitle}</p>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </header>
  );
}
