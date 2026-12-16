import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { useLocation } from "react-router-dom";
import { api } from "../services/api";
import type { Workspace } from "../types";

interface Ctx {
  workspaces: Workspace[];
  active: Workspace | null;
  activeId: string | null;
  refresh: () => void;
}

const WorkspaceContext = createContext<Ctx>({ workspaces: [], active: null, activeId: null, refresh: () => {} });

/** The active workspace lives in the URL (/w/:id/...), so every link is shareable. */
export function WorkspaceProvider({ children }: { children: ReactNode }) {
  const { pathname } = useLocation();
  const id = /^\/w\/([^/]+)/.exec(pathname)?.[1];
  const [workspaces, setWorkspaces] = useState<Workspace[]>([]);
  const [active, setActive] = useState<Workspace | null>(null);

  const currentId = useRef(id);
  currentId.current = id;

  const refresh = useCallback(() => {
    api.workspaces.list().then(setWorkspaces).catch(() => setWorkspaces([]));
    // ignore a late reply when the user has already moved on to another workspace
    const show = (w: Workspace | null) => { if (currentId.current === id) setActive(w); };
    if (id) api.workspaces.get(id).then(show).catch(() => show(null));
    else setActive(null);
  }, [id]);

  useEffect(refresh, [refresh]);

  return (
    <WorkspaceContext.Provider value={{ workspaces, active, activeId: id ?? null, refresh }}>
      {children}
    </WorkspaceContext.Provider>
  );
}

export const useWorkspace = () => useContext(WorkspaceContext);
