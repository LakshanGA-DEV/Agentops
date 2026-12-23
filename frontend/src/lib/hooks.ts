"use client";

import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";
import { api, ApiError, message } from "./api";

export interface Resource<T> {
  data: T | undefined;
  error: string | null;
  status: number | null;
  loading: boolean;
  reload: () => Promise<void>;
}

/** Load a path and keep it current. Pass null to wait. `poll` is in milliseconds; a hidden tab does not poll. */
export function useApi<T>(path: string | null, poll?: number | ((data: T) => number | false)): Resource<T> {
  const [state, setState] = useState<{ path: string | null; data?: T; error: ApiError | string | null }>({
    path: null,
    error: null,
  });
  const latest = useRef(0);

  const load = useCallback(async () => {
    if (!path) return;
    const ticket = ++latest.current;
    try {
      const data = await api.get<T>(path);
      if (ticket === latest.current) setState({ path, data, error: null });
    } catch (error) {
      if (ticket !== latest.current) return;
      const problem = error instanceof ApiError ? error : message(error);
      // Keep showing the last good data while a refresh fails.
      setState((old) => ({ path, data: old.path === path ? old.data : undefined, error: problem }));
    }
  }, [path]);

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- the state is set after the request returns
    void load();
    const ticket = latest;
    return () => {
      ticket.current++; // an answer that arrives after this belongs to a page that is gone
    };
  }, [load]);

  const current = state.path === path;
  const data = current ? state.data : undefined;
  const wait = data === undefined ? false : typeof poll === "function" ? poll(data) : (poll ?? false);
  useEffect(() => {
    if (!wait) return;
    const timer = setInterval(() => {
      if (!document.hidden) void load();
    }, wait);
    return () => clearInterval(timer);
  }, [wait, load]);

  const error = current ? state.error : null;
  return {
    data,
    error: error ? message(error) : null,
    status: error instanceof ApiError ? error.status : null,
    loading: path !== null && data === undefined && !error,
    reload: load,
  };
}

/** A page's filters live in the address, so a view can be bookmarked, shared and restored with Back. */
export function useQueryState<K extends string>(defaults: Record<K, string>) {
  const router = useRouter();
  const pathname = usePathname();
  const params = useSearchParams();
  const values = Object.fromEntries(
    Object.entries<string>(defaults).map(([k, fallback]) => [k, params.get(k) ?? fallback]),
  ) as Record<K, string>;
  const set = useCallback(
    (changes: Partial<Record<K, string>>) => {
      const next = new URLSearchParams(window.location.search);
      for (const [key, value] of Object.entries<string | undefined>(changes)) {
        if (!value || value === defaults[key as K]) next.delete(key);
        else next.set(key, value);
      }
      const text = next.toString();
      router.replace(text ? `${pathname}?${text}` : pathname, { scroll: false });
    },
    // `defaults` is a constant literal at every call site.
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [router, pathname],
  );
  return [values, set] as const;
}

export function useDebounced<T>(value: T, delay = 250): T {
  const [settled, setSettled] = useState(value);
  useEffect(() => {
    const timer = setTimeout(() => setSettled(value), delay);
    return () => clearTimeout(timer);
  }, [value, delay]);
  return settled;
}

/** Run an action once at a time and report its outcome. */
export function useAction() {
  const [busy, setBusy] = useState(false);
  const running = useRef(false);
  const run = useCallback(async <T>(action: () => Promise<T>, onError: (text: string) => void): Promise<T | undefined> => {
    if (running.current) return undefined;
    running.current = true;
    setBusy(true);
    try {
      return await action();
    } catch (error) {
      onError(message(error));
      return undefined;
    } finally {
      running.current = false;
      setBusy(false);
    }
  }, []);
  return { busy, run };
}

/** Warn before leaving a page that has unsaved changes. */
export function useUnsavedWarning(dirty: boolean) {
  useEffect(() => {
    if (!dirty) return;
    const warn = (event: BeforeUnloadEvent) => event.preventDefault();
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirty]);
}

export function useReducedMotion(): boolean {
  const [reduced, setReduced] = useState(false);
  useEffect(() => {
    const media = window.matchMedia("(prefers-reduced-motion: reduce)");
    const update = () => {
      const own = document.documentElement.dataset.motion;
      setReduced(own === "reduced" || (own !== "full" && media.matches));
    };
    update();
    media.addEventListener("change", update);
    const observer = new MutationObserver(update);
    observer.observe(document.documentElement, { attributeFilter: ["data-motion"] });
    return () => {
      media.removeEventListener("change", update);
      observer.disconnect();
    };
  }, []);
  return reduced;
}
