"use client";

import { usePathname, useRouter } from "next/navigation";
import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { api, ApiError, message } from "./api";
import { setTimeZone } from "./format";
import type { Me, Project, Role, User, Workspace } from "./types";

interface Session {
  user: User;
  workspace: Workspace;
  project: Project;
  role: Role;
  /** Prefix a path with the current project. */
  p: (path?: string) => string;
  can: (...roles: Role[]) => boolean;
  selectProject: (id: string) => void;
  refresh: () => Promise<Me | undefined>;
  signOut: () => Promise<void>;
}

const Context = createContext<Session | null>(null);
const STORAGE = "agentops.project";

export const LEAD: Role[] = ["owner", "admin"];
export const BUILD: Role[] = ["owner", "admin", "researcher", "developer"];

export function applyPreferences(preferences: User["preferences"]) {
  const root = document.documentElement;
  root.dataset.theme = preferences.theme ?? "neon";
  root.dataset.motion = preferences.motion ?? "system";
  root.dataset.density = preferences.density ?? "comfortable";
}

function remembered(): string | null {
  try {
    return localStorage.getItem(STORAGE);
  } catch {
    return null;
  }
}

/** Opens this project on the next load. */
export function rememberProject(id: string) {
  try {
    localStorage.setItem(STORAGE, id);
  } catch {
    // Private browsing: the choice simply lasts for this visit.
  }
}

export function SessionProvider({ children, fallback }: { children: ReactNode; fallback: (error: string | null) => ReactNode }) {
  const router = useRouter();
  const pathname = usePathname();
  const [me, setMe] = useState<Me | null>(null);
  const [projectId, setProjectId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    try {
      const next = await api.get<Me>("/auth/me");
      applyPreferences(next.user.preferences);
      setMe(next);
      setError(null);
      return next;
    } catch (problem) {
      if (problem instanceof ApiError && problem.status === 401) {
        router.replace(`/login?next=${encodeURIComponent(window.location.pathname + window.location.search)}`);
      } else {
        setError(message(problem));
      }
      return undefined;
    }
  }, [router]);

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- the state is set after the request returns
    void refresh();
  }, [refresh]);

  const projects = useMemo(() => me?.workspaces.flatMap((w) => w.projects) ?? [], [me]);
  const wanted = projectId ?? (me ? remembered() : null);
  const project = projects.find((x) => x.id === wanted) ?? projects[0];
  const workspace = me?.workspaces.find((w) => w.id === project?.workspace_id);

  useEffect(() => {
    if (me && !project) router.replace("/onboarding");
  }, [me, project, router]);

  useEffect(() => setTimeZone(project?.settings?.regional?.timezone), [project]);

  const selectProject = useCallback(
    (id: string) => {
      rememberProject(id);
      setProjectId(id);
      // A detail page belongs to the old project, so go to that section's list instead.
      const section = "/" + (pathname.split("/")[1] ?? "overview");
      if (pathname !== section) router.push(section);
    },
    [pathname, router],
  );

  const value = useMemo<Session | null>(() => {
    if (!me || !project || !workspace) return null;
    return {
      user: me.user,
      workspace,
      project,
      role: workspace.role,
      p: (path = "") => `/projects/${project.id}${path}`,
      can: (...roles) => roles.includes(workspace.role),
      selectProject,
      refresh,
      signOut: async () => {
        await api.post("/auth/logout").catch(() => undefined);
        // A full reload clears every cached answer of the previous person.
        // eslint-disable-next-line @next/next/no-location-assign-relative-destination
        window.location.assign("/login");
      },
    };
  }, [me, project, workspace, selectProject, refresh]);

  if (!value) return <>{fallback(error)}</>;
  // The key resets every page's local state when the project changes.
  return (
    <Context.Provider value={value}>
      <div key={value.project.id} className="contents">{children}</div>
    </Context.Provider>
  );
}

export function useSession(): Session {
  const value = useContext(Context);
  if (!value) throw new Error("useSession must be used inside SessionProvider");
  return value;
}
