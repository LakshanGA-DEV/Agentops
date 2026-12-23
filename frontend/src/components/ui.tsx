"use client";

import { AlertTriangle, Check, ChevronLeft, ChevronRight, Copy, Info, Inbox, Loader2, RefreshCw, Search, X } from "lucide-react";
import Link from "next/link";
import {
  createContext, useCallback, useContext, useEffect, useId, useRef, useState,
  type ButtonHTMLAttributes, type ComponentType, type InputHTMLAttributes, type KeyboardEvent, type ReactNode,
  type SelectHTMLAttributes, type TextareaHTMLAttributes,
} from "react";
import { message } from "@/lib/api";
import type { Resource } from "@/lib/hooks";

export const cx = (...parts: (string | false | null | undefined)[]) => parts.filter(Boolean).join(" ");
export type Tone = "mint" | "crimson" | "gold" | "azure" | "violet" | "ember" | "rose" | "slate";
export type Icon = ComponentType<{ className?: string; "aria-hidden"?: boolean }>;

const TONES: Record<Tone, string> = {
  mint: "border-mint/35 bg-mint/10 text-mint",
  crimson: "border-crimson/40 bg-crimson/12 text-[#ff7484]",
  gold: "border-gold/40 bg-gold/10 text-gold-hi",
  azure: "border-azure/40 bg-azure/10 text-[#7accff]",
  violet: "border-violet/45 bg-violet/12 text-[#d0a6ff]",
  ember: "border-ember/40 bg-ember/10 text-[#ffb070]",
  rose: "border-rose/40 bg-rose/10 text-[#ff94c0]",
  slate: "border-line-strong bg-white/4 text-soft",
};

/* ------------------------------------------------------------------ buttons */

type Variant = "primary" | "secondary" | "ghost" | "danger";
const VARIANTS: Record<Variant, string> = {
  primary: "bg-gradient-to-b from-gold-hi to-gold text-[#1c1202] font-semibold shadow-gold hover:brightness-110",
  secondary: "border border-line-strong bg-raised text-ink hover:border-gold/60 hover:bg-[#1d1a29]",
  ghost: "text-soft hover:bg-white/6 hover:text-ink",
  danger: "border border-crimson/60 bg-crimson/15 text-[#ff8b98] hover:bg-crimson/25 hover:text-white",
};
const buttonClass = (variant: Variant, small?: boolean, className?: string) =>
  cx(
    "inline-flex shrink-0 items-center justify-center gap-2 whitespace-nowrap rounded-md transition-[background,border,filter,color] duration-150 disabled:opacity-45 disabled:hover:brightness-100",
    small ? "min-h-8 px-2.5 text-[13px]" : "min-h-[38px] px-4 text-sm",
    VARIANTS[variant],
    className,
  );

export function Button({
  variant = "secondary", small, busy, icon: Glyph, children, className, disabled, type = "button", ...rest
}: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant; small?: boolean; busy?: boolean; icon?: Icon }) {
  return (
    <button type={type} className={buttonClass(variant, small, className)} disabled={disabled || busy} aria-busy={busy || undefined} {...rest}>
      {busy ? <Loader2 className="size-4 animate-spin" aria-hidden /> : Glyph && <Glyph className="size-4" aria-hidden />}
      {children}
    </button>
  );
}

export function ButtonLink({ href, variant = "secondary", small, icon: Glyph, children, className }: {
  href: string; variant?: Variant; small?: boolean; icon?: Icon; children: ReactNode; className?: string;
}) {
  return (
    <Link href={href} className={buttonClass(variant, small, className)}>
      {Glyph && <Glyph className="size-4" aria-hidden />}
      {children}
    </Link>
  );
}

export function IconButton({ label, icon: Glyph, className, ...rest }: ButtonHTMLAttributes<HTMLButtonElement> & { label: string; icon: Icon }) {
  return (
    <button type="button" aria-label={label} title={label} className={cx("grid size-9 shrink-0 place-items-center rounded-md text-soft transition-colors hover:bg-white/7 hover:text-ink disabled:opacity-40", className)} {...rest}>
      <Glyph className="size-[18px]" aria-hidden />
    </button>
  );
}

export function CopyButton({ text, label = "Copy" }: { text: string; label?: string }) {
  const [state, setState] = useState<"idle" | "done" | "failed">("idle");
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(text);
      setState("done");
    } catch {
      setState("failed");
    }
    setTimeout(() => setState("idle"), 1800);
  };
  return (
    <Button small variant="ghost" icon={state === "done" ? Check : Copy} onClick={copy} aria-live="polite">
      {state === "done" ? "Copied" : state === "failed" ? "Select and copy" : label}
    </Button>
  );
}

/* ------------------------------------------------------------------ surfaces */

export function Panel({ title, note, actions, children, className, flush }: {
  title?: ReactNode; note?: ReactNode; actions?: ReactNode; children: ReactNode; className?: string; flush?: boolean;
}) {
  return (
    <section className={cx("panel min-w-0", className)}>
      {(title || actions) && (
        <header className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2 px-5 pt-4 pb-3">
          <div className="min-w-0">
            {title && <h2 className="text-[15px] font-semibold">{title}</h2>}
            {note && <p className="mt-0.5 text-[13px] text-mute">{note}</p>}
          </div>
          {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
        </header>
      )}
      <div className={flush ? "" : cx("px-5 pb-5", !(title || actions) && "pt-5")}>{children}</div>
    </section>
  );
}

export function Badge({ tone = "slate", icon: Glyph, dot, pulse, children }: {
  tone?: Tone; icon?: Icon; dot?: boolean; pulse?: boolean; children: ReactNode;
}) {
  return (
    <span className={cx("inline-flex items-center gap-1.5 whitespace-nowrap rounded-full border px-2.5 py-0.5 text-xs font-medium", TONES[tone])}>
      {dot && <span aria-hidden className={cx("size-1.5 rounded-full bg-current", pulse && "animate-pulse-dot")} />}
      {Glyph && <Glyph className="size-3.5" aria-hidden />}
      {children}
    </span>
  );
}

const STATUS: Record<string, [Tone, string, boolean?]> = {
  completed: ["mint", "Completed"], pass: ["mint", "Passed"], approved: ["mint", "Approved"], connected: ["mint", "Connected"],
  resisted: ["mint", "Resisted"], fixed: ["mint", "Fixed"], ok: ["mint", "OK"], active: ["mint", "Active"], accepted: ["azure", "Accepted"],
  failed: ["crimson", "Failed"], fail: ["crimson", "Did not pass"], rejected: ["crimson", "Rejected"], error: ["crimson", "Error"],
  compromised: ["crimson", "Compromised"], suspended: ["crimson", "Suspended"], revoked: ["slate", "Revoked"],
  running: ["gold", "Running", true], queued: ["azure", "Queued", true], pending: ["gold", "Pending"], open: ["gold", "Open"],
  awaiting_approval: ["violet", "Needs approval"], blocked: ["gold", "Blocked"], interrupted: ["ember", "Interrupted"],
  cancelled: ["slate", "Cancelled"], expired: ["slate", "Expired"], unscored: ["slate", "Unscored"], untested: ["slate", "Not tested"],
  inactive: ["slate", "Inactive"], draft: ["slate", "Draft"], inconclusive: ["slate", "Inconclusive"], skipped: ["slate", "Skipped"],
  scored: ["mint", "Scored"], stopped: ["ember", "Stopped at a limit"], insufficient: ["gold", "Not enough evidence"], none: ["slate", "No threshold set"],
  correct: ["mint", "Correct"], partial: ["gold", "Partly correct"], incorrect: ["crimson", "Incorrect"], unsupported: ["ember", "Unsupported"],
  abstained: ["azure", "Declined"], invalid: ["ember", "Unreadable"], missing: ["slate", "No answer"], unverifiable: ["slate", "Not checked"],
  evaluated: ["mint", "Evaluated"], not_evaluated: ["slate", "Not evaluated"], not_supported: ["slate", "Not supported"],
  warn: ["gold", "Look at this"], info: ["azure", "For information"], unknown: ["slate", "Unknown"], not_run: ["slate", "Not run"],
};
export function Status({ value }: { value: string }) {
  const [tone, label, pulse] = STATUS[value] ?? ["slate", value];
  return <Badge tone={tone} dot pulse={pulse}>{label}</Badge>;
}

const RISK: Record<string, Tone> = { critical: "crimson", high: "ember", medium: "gold", low: "azure", none: "slate" };
export const Risk = ({ level }: { level: string }) => (
  <Badge tone={RISK[level] ?? "slate"}>{level.charAt(0).toUpperCase() + level.slice(1)}</Badge>
);

export const SyntheticBadge = () => <Badge tone="violet">Synthetic</Badge>;

/** Objective checks and model opinions always look different: solid square against dashed circle. */
export function Nature({ value }: { value: string }) {
  if (value === "subjective") {
    return (
      <span className="inline-flex items-center gap-1.5 whitespace-nowrap rounded-full border border-dashed border-violet/70 px-2.5 py-0.5 text-xs font-medium text-[#d0a6ff]">
        <span aria-hidden className="size-2 rounded-full border border-current" />Model opinion
      </span>
    );
  }
  return (
    <span className="inline-flex items-center gap-1.5 whitespace-nowrap rounded-sm border border-azure/50 bg-azure/10 px-2.5 py-0.5 text-xs font-medium text-[#7accff]">
      <span aria-hidden className="size-2 bg-current" />{value === "unavailable" ? "Plugin missing" : "Objective check"}
    </span>
  );
}

export function Notice({ tone = "azure", title, children, action }: { tone?: Tone; title?: string; children: ReactNode; action?: ReactNode }) {
  const Glyph = tone === "crimson" || tone === "gold" || tone === "ember" ? AlertTriangle : Info;
  return (
    <div role={tone === "crimson" ? "alert" : "note"} className={cx("flex items-start gap-3 rounded-md border px-3.5 py-2.5 text-[13px]", TONES[tone])}>
      <Glyph className="mt-0.5 size-4 shrink-0" aria-hidden />
      <div className="min-w-0 flex-1 text-soft">
        {title && <p className="font-semibold text-ink">{title}</p>}
        {children}
      </div>
      {action}
    </div>
  );
}

/* ------------------------------------------------------------------ states */

export const Skeleton = ({ className }: { className?: string }) => <div aria-hidden className={cx("shimmer rounded-md", className)} />;

export function Empty({ icon: Glyph = Inbox, title, children, action }: { icon?: Icon; title: string; children?: ReactNode; action?: ReactNode }) {
  return (
    <div className="flex flex-col items-center px-6 py-12 text-center">
      <span className="mb-4 grid size-12 place-items-center rounded-lg border border-line-strong bg-raised text-gold"><Glyph className="size-6" aria-hidden /></span>
      <p className="font-semibold">{title}</p>
      {children && <div className="mt-1 max-w-md text-[13px] text-soft">{children}</div>}
      {action && <div className="mt-5 flex flex-wrap justify-center gap-2">{action}</div>}
    </div>
  );
}

export function ErrorState({ text, retry }: { text: string; retry?: () => void }) {
  return (
    <div role="alert" className="flex flex-col items-center px-6 py-12 text-center">
      <span className="mb-4 grid size-12 place-items-center rounded-lg border border-crimson/50 bg-crimson/10 text-crimson"><AlertTriangle className="size-6" aria-hidden /></span>
      <p className="font-semibold">This could not be loaded</p>
      <p className="mt-1 max-w-md text-[13px] text-soft">{text}</p>
      {retry && <Button className="mt-5" icon={RefreshCw} onClick={retry}>Try again</Button>}
    </div>
  );
}

/** Loading, error and ready states for anything that comes from the API. */
export function Async<T>({ resource, skeleton, children }: { resource: Resource<T>; skeleton?: ReactNode; children: (data: T) => ReactNode }) {
  if (resource.data !== undefined) {
    return (
      <>
        {resource.error && <div className="mb-4"><Notice tone="gold" title="Showing earlier data">{resource.error}</Notice></div>}
        {children(resource.data)}
      </>
    );
  }
  if (resource.error) return <div className="panel"><ErrorState text={resource.error} retry={() => void resource.reload()} /></div>;
  return (
    <div role="status" aria-label="Loading">
      {skeleton ?? <div className="space-y-4"><Skeleton className="h-28" /><Skeleton className="h-72" /></div>}
    </div>
  );
}

/* ------------------------------------------------------------------ forms */

export function Field({ label, hint, error, required, children, className }: {
  label: string; hint?: ReactNode; error?: string | null; required?: boolean; className?: string;
  children: (props: { id: string; "aria-describedby"?: string; "aria-invalid"?: true; required?: boolean }) => ReactNode;
}) {
  const id = useId();
  const described = error ? `${id}-error` : hint ? `${id}-hint` : undefined;
  return (
    <div className={className}>
      <label htmlFor={id} className="mb-1.5 block text-[13px] font-medium text-soft">
        {label}{!required && required !== undefined && <span className="ml-1.5 font-normal text-mute">Optional</span>}
      </label>
      {children({ id, "aria-describedby": described, "aria-invalid": error ? true : undefined, required })}
      {error ? <p id={`${id}-error`} className="mt-1.5 text-[13px] text-[#ff7484]">{error}</p>
        : hint && <p id={`${id}-hint`} className="mt-1.5 text-[13px] text-mute">{hint}</p>}
    </div>
  );
}

export const Input = ({ className, ...rest }: InputHTMLAttributes<HTMLInputElement>) => <input className={cx("field", className)} {...rest} />;
export const Textarea = ({ className, rows = 4, ...rest }: TextareaHTMLAttributes<HTMLTextAreaElement>) => (
  <textarea rows={rows} className={cx("field resize-y", className)} {...rest} />
);
export const Select = ({ className, children, ...rest }: SelectHTMLAttributes<HTMLSelectElement>) => (
  <select className={cx("field", className)} {...rest}>{children}</select>
);

export function Toggle({ checked, onChange, label, hint, disabled }: { checked: boolean; onChange: (v: boolean) => void; label: string; hint?: string; disabled?: boolean }) {
  const id = useId();
  return (
    <div className="flex items-start justify-between gap-6 py-2.5">
      <div>
        <p id={id} className="text-sm">{label}</p>
        {hint && <p className="text-[13px] text-mute">{hint}</p>}
      </div>
      <button type="button" role="switch" aria-checked={checked} aria-labelledby={id} disabled={disabled} onClick={() => onChange(!checked)}
        className={cx("relative mt-0.5 h-6 w-11 shrink-0 rounded-full border transition-colors disabled:opacity-45", checked ? "border-gold bg-gold" : "border-line-strong bg-raised")}>
        <span className={cx("absolute top-[3px] size-4 rounded-full transition-[left] duration-150", checked ? "left-[23px] bg-[#1c1202]" : "left-[3px] bg-soft")} />
      </button>
    </div>
  );
}

export function SearchBox({ value, onChange, placeholder, className }: { value: string; onChange: (v: string) => void; placeholder: string; className?: string }) {
  return (
    <div className={cx("relative min-w-0", className)}>
      <Search className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-mute" aria-hidden />
      <input type="search" aria-label={placeholder} placeholder={placeholder} value={value} onChange={(e) => onChange(e.target.value)} className="field pl-9" />
    </div>
  );
}

export function Checkbox({ checked, onChange, children, disabled }: { checked: boolean; onChange: (v: boolean) => void; children: ReactNode; disabled?: boolean }) {
  return (
    <label className={cx("flex cursor-pointer items-start gap-2.5 text-sm", disabled && "opacity-50")}>
      <input type="checkbox" checked={checked} disabled={disabled} onChange={(e) => onChange(e.target.checked)} className="mt-0.5 size-4 shrink-0 accent-gold" />
      <span className="min-w-0">{children}</span>
    </label>
  );
}

/* ------------------------------------------------------------------ tabs */

export interface TabItem { id: string; label: string; count?: number }

export function Tabs({ items, value, onChange, label }: { items: TabItem[]; value: string; onChange: (id: string) => void; label: string }) {
  const move = (event: KeyboardEvent<HTMLDivElement>) => {
    const step = { ArrowRight: 1, ArrowLeft: -1 }[event.key];
    if (!step) return;
    event.preventDefault();
    const index = items.findIndex((t) => t.id === value);
    const next = items[(index + step + items.length) % items.length];
    if (!next) return;
    onChange(next.id);
    (event.currentTarget.querySelector(`[data-tab="${next.id}"]`) as HTMLElement | null)?.focus();
  };
  return (
    <div role="tablist" aria-label={label} onKeyDown={move} className="flex max-w-full gap-1 overflow-x-auto rounded-lg border border-line bg-[#0b0a13] p-1">
      {items.map((tab) => {
        const active = tab.id === value;
        return (
          <button key={tab.id} type="button" role="tab" data-tab={tab.id} aria-selected={active} tabIndex={active ? 0 : -1} onClick={() => onChange(tab.id)}
            className={cx("flex items-center gap-2 whitespace-nowrap rounded-md border px-3.5 py-1.5 text-[13px] font-medium transition-colors",
              active ? "border-gold/70 bg-gold/12 text-ink shadow-[inset_0_-2px_0_var(--color-gold)]" : "border-transparent text-soft hover:bg-white/5 hover:text-ink")}>
            {tab.label}
            {tab.count !== undefined && <span className={cx("num rounded-full px-1.5 text-[11px]", active ? "bg-gold text-[#1c1202]" : "bg-white/8 text-soft")}>{tab.count}</span>}
          </button>
        );
      })}
    </div>
  );
}

/* ------------------------------------------------------------------ tables */

export interface Column<T> { key: string; header: string; cell: (row: T) => ReactNode; align?: "right"; width?: string; hide?: "sm" | "md" | "lg" }
const HIDE = { sm: "max-sm:hidden", md: "max-md:hidden", lg: "max-lg:hidden" };

export function Table<T>({ columns, rows, rowKey, href, onSelect, selected, caption, empty }: {
  columns: Column<T>[]; rows: T[]; rowKey: (row: T) => string; href?: (row: T) => string; onSelect?: (row: T) => void;
  selected?: string; caption: string; empty?: ReactNode;
}) {
  if (!rows.length) return <>{empty ?? <Empty title="Nothing here yet" />}</>;
  return (
    <div className="relative overflow-x-auto" tabIndex={0} role="region" aria-label={caption}>
      <table className="w-full border-collapse text-left">
        <caption className="sr-only">{caption}</caption>
        <thead>
          <tr className="border-b border-line bg-white/3 text-[13px] text-mute">
            {columns.map((c) => (
              <th key={c.key} scope="col" style={{ width: c.width }} className={cx("px-3.5 py-2.5 font-medium whitespace-nowrap", c.align === "right" && "text-right", c.hide && HIDE[c.hide])}>{c.header}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => {
            const key = rowKey(row);
            return (
              <tr key={key} aria-selected={selected === key || undefined}
                className={cx("border-b border-line/70 transition-colors last:border-0", (href || onSelect) && "hover:bg-white/4", selected === key && "bg-crimson/12")}>
                {columns.map((c, index) => (
                  <td key={c.key} className={cx("table-cell align-middle", c.align === "right" && "num text-right whitespace-nowrap", c.hide && HIDE[c.hide])}>
                    {index === 0 && href ? <Link href={href(row)} className="block rounded-sm hover:text-gold-hi">{c.cell(row)}</Link>
                      : index === 0 && onSelect ? <button type="button" onClick={() => onSelect(row)} className="block w-full rounded-sm text-left hover:text-gold-hi">{c.cell(row)}</button>
                      : c.cell(row)}
                  </td>
                ))}
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

export function Pager({ total, limit, offset, onChange }: { total: number; limit: number; offset: number; onChange: (offset: number) => void }) {
  if (total <= limit) return null;
  return (
    <nav aria-label="Pages" className="flex items-center justify-between border-t border-line px-4 py-2.5 text-[13px] text-soft">
      <span className="num">{offset + 1} to {Math.min(offset + limit, total)} of {total.toLocaleString("en-US")}</span>
      <span className="flex gap-1">
        <IconButton label="Previous page" icon={ChevronLeft} disabled={offset === 0} onClick={() => onChange(Math.max(0, offset - limit))} />
        <IconButton label="Next page" icon={ChevronRight} disabled={offset + limit >= total} onClick={() => onChange(offset + limit)} />
      </span>
    </nav>
  );
}

/* ------------------------------------------------------------------ overlays */

/** Native <dialog>: focus trapping, Escape and the inert background come from the browser. */
export function Dialog({ open, onClose, title, children, footer, side, wide }: {
  open: boolean; onClose: () => void; title: string; children: ReactNode; footer?: ReactNode; side?: boolean; wide?: boolean;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const id = useId();
  useEffect(() => {
    if (!open) return;
    // The dialog leaves the page when it closes, so focus has to be handed back by hand.
    const before = document.activeElement as HTMLElement | null;
    return () => before?.focus?.();
  }, [open]);
  useEffect(() => {
    const dialog = ref.current;
    if (open && dialog && !dialog.open) {
      dialog.showModal();
      // The browser picks the first button, which is Close. Someone who opens a form wants its first field.
      dialog.querySelector<HTMLElement>("[data-dialog-body] :is(input, select, textarea):not([type=file], [disabled])")?.focus();
    }
    if (!open && dialog?.open) dialog.close();
  }, [open]);
  if (!open) return null;
  return (
    <dialog ref={ref} aria-labelledby={id} onClose={onClose} onCancel={onClose}
      onMouseDown={(e) => { if (e.target === e.currentTarget) onClose(); }}
      className={cx("border border-line-strong bg-panel p-0 text-ink shadow-dialog backdrop:bg-black/70 backdrop:backdrop-blur-[2px]",
        side ? "animate-slide m-0 ml-auto h-dvh max-h-dvh w-full max-w-xl rounded-l-xl" : cx("animate-rise m-auto w-[calc(100%-2rem)] rounded-xl", wide ? "max-w-3xl" : "max-w-lg"))}>
      <div className={cx("flex flex-col", side ? "h-full" : "max-h-[86dvh]")}>
        <header className="flex items-center justify-between gap-4 border-b border-line px-5 py-3.5">
          <h2 id={id} className="text-base font-semibold">{title}</h2>
          <IconButton label="Close" icon={X} onClick={onClose} />
        </header>
        <div data-dialog-body className="flex-1 overflow-y-auto px-5 py-5">{children}</div>
        {footer && <footer className="flex flex-wrap justify-end gap-2 border-t border-line px-5 py-3.5">{footer}</footer>}
      </div>
    </dialog>
  );
}

export function Confirm({ open, onClose, onConfirm, title, children, action, phrase }: {
  open: boolean; onClose: () => void; onConfirm: () => Promise<void>; title: string; children: ReactNode; action: string; phrase?: string;
}) {
  const [typed, setTyped] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const confirm = async () => {
    setBusy(true);
    setError(null);
    try {
      await onConfirm();
      setTyped("");
      onClose();
    } catch (problem) {
      setError(message(problem));
    } finally {
      setBusy(false);
    }
  };
  return (
    <Dialog open={open} onClose={onClose} title={title}
      footer={<><Button onClick={onClose}>Keep it</Button><Button variant="danger" busy={busy} disabled={phrase !== undefined && typed !== phrase} onClick={confirm}>{action}</Button></>}>
      <div className="space-y-4 text-sm text-soft">
        {children}
        {phrase !== undefined && <Field label={`Type "${phrase}" to confirm`}>{(f) => <Input {...f} value={typed} onChange={(e) => setTyped(e.target.value)} autoComplete="off" />}</Field>}
        {error && <Notice tone="crimson">{error}</Notice>}
      </div>
    </Dialog>
  );
}

type Toast = { id: number; text: string; tone: "mint" | "crimson" };
const ToastContext = createContext<(text: string, tone?: Toast["tone"]) => void>(() => undefined);
export const useToast = () => useContext(ToastContext);

export function ToastProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<Toast[]>([]);
  const next = useRef(0);
  const push = useCallback((text: string, tone: Toast["tone"] = "mint") => {
    const id = next.current++;
    setToasts((list) => [...list.slice(-3), { id, text, tone }]);
    // Errors stay until dismissed; confirmations leave on their own.
    if (tone === "mint") setTimeout(() => setToasts((list) => list.filter((t) => t.id !== id)), 4500);
  }, []);
  return (
    <ToastContext.Provider value={push}>
      {children}
      <div aria-live="polite" className="fixed right-6 bottom-6 z-70 flex w-[min(24rem,calc(100%-3rem))] flex-col gap-2">
        {toasts.map((t) => (
          <div key={t.id} role={t.tone === "crimson" ? "alert" : "status"} className={cx("animate-rise flex items-start gap-3 rounded-lg border bg-panel px-4 py-3 text-sm shadow-dialog", t.tone === "mint" ? "border-mint/50" : "border-crimson/60")}>
            {t.tone === "mint" ? <Check className="mt-0.5 size-4 shrink-0 text-mint" aria-hidden /> : <AlertTriangle className="mt-0.5 size-4 shrink-0 text-crimson" aria-hidden />}
            <span className="min-w-0 flex-1 break-words">{t.text}</span>
            <button type="button" aria-label="Dismiss" onClick={() => setToasts((list) => list.filter((x) => x.id !== t.id))} className="text-mute hover:text-ink"><X className="size-4" aria-hidden /></button>
          </div>
        ))}
      </div>
    </ToastContext.Provider>
  );
}

/* ------------------------------------------------------------------ data display */

/** A term and its value. Use inside <dl>. */
export function Fact({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="min-w-0">
      <dt className="text-[13px] text-mute">{label}</dt>
      <dd className="mt-0.5 break-words">{children}</dd>
    </div>
  );
}

export function Meter({ value, tone = "gold", label }: { value: number | null; tone?: Tone; label: string }) {
  const fill: Record<Tone, string> = { gold: "from-[#d98a10] to-gold-hi", mint: "from-[#12a15c] to-mint", crimson: "from-[#a3142c] to-crimson", azure: "from-[#0e6fb5] to-azure", violet: "from-[#6a2fb8] to-violet", ember: "from-[#b8520a] to-ember", rose: "from-[#a81f5b] to-rose", slate: "from-[#5a566e] to-slate" };
  return (
    <div role="meter" aria-label={label} aria-valuemin={0} aria-valuemax={100} aria-valuenow={value === null ? undefined : Math.round(value * 100)} aria-valuetext={value === null ? "Not available" : undefined}
      className="h-2.5 w-full overflow-hidden rounded-[3px] bg-white/7">
      {value !== null && <div className={cx("h-full rounded-[3px] bg-gradient-to-r transition-[width] duration-500", fill[tone])} style={{ width: `${Math.max(0, Math.min(1, value)) * 100}%` }} />}
    </div>
  );
}

const TOKEN = /("(?:[^"\\]|\\.)*"(?=\s*:))|("(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*')|(#[^\n]*)|\b(true|false|null|None|True|False|import|from|with|as|def|return|if|for|in|raise|class|except|try|pass|export|const|await)\b|(-?\b\d+(?:\.\d+)?\b)/g;
const PAINT = ["", "text-[#7accff]", "text-[#9be7b8]", "text-mute italic", "text-[#ff94a4]", "text-gold-hi"];

// Prose such as a question or an answer stays plain: "in" and "with" are not keywords there.
const LOOKS_LIKE_CODE = /^\s*[[{"]|^(from|import|def|class|export|const|pip|with) .*[=({.:]|^\w+=|\n(from|import|def|class|export|const|with) /;

/** Small highlighter for JSON, Python and shell. It builds React nodes, so recorded text can never become markup. */
export function Code({ text, title: heading, wrap = true, max = "24rem" }: { text: string; title?: string; wrap?: boolean; max?: string }) {
  const nodes: ReactNode[] = [];
  const shown = text.length > 60_000 ? text.slice(0, 60_000) + "\n…" : text;
  let last = 0;
  for (const match of LOOKS_LIKE_CODE.test(shown) ? shown.matchAll(TOKEN) : []) {
    const group = match.slice(1).findIndex((g) => g !== undefined) + 1;
    if (match.index > last) nodes.push(shown.slice(last, match.index));
    nodes.push(<span key={match.index} className={PAINT[group]}>{match[0]}</span>);
    last = match.index + match[0].length;
  }
  nodes.push(shown.slice(last));
  return (
    <div className="overflow-hidden rounded-md border border-line bg-[#07060d]">
      {heading !== undefined && (
        <div className="flex items-center justify-between border-b border-line bg-white/3 py-1 pr-1 pl-3.5 text-[13px] text-soft">{heading}<CopyButton text={text} /></div>
      )}
      <pre tabIndex={0} style={{ maxHeight: max }} className={cx("overflow-auto px-3.5 py-3 text-[12.5px] leading-relaxed", wrap && "break-words whitespace-pre-wrap")}><code>{nodes}</code></pre>
    </div>
  );
}
