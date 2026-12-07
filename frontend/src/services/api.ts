import type {
  AskResponse, AuthorCandidate, Chunk, ClaimVerdict, FigureHit, Health, Job, PaperDetail, Profile,
  Publication, SearchHit, Seed, Workspace, WorkspaceStats, WorkspaceType, RefreshSchedule,
} from "../types";

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

async function req<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = init.body instanceof FormData ? init.headers : { "Content-Type": "application/json", ...init.headers };
  const res = await fetch(`/api${path}`, { ...init, headers });
  if (!res.ok) {
    let msg = res.statusText;
    try {
      const body = await res.json();
      msg = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail ?? body);
    } catch {
      /* not json */
    }
    throw new ApiError(res.status, msg);
  }
  if (res.status === 204) return undefined as T;
  return res.json() as Promise<T>;
}

const json = (body: unknown) => JSON.stringify(body);
const qs = (params: Record<string, string | number | undefined | null>) => {
  const p = new URLSearchParams();
  Object.entries(params).forEach(([k, v]) => {
    if (v !== undefined && v !== null && v !== "") p.set(k, String(v));
  });
  const s = p.toString();
  return s ? `?${s}` : "";
};

export interface NewWorkspace {
  name: string;
  type: WorkspaceType;
  description?: string;
  seed?: Record<string, unknown>;
  rules?: Record<string, unknown>;
  domain_prompt?: string;
  refresh_schedule?: RefreshSchedule;
  build?: boolean;
  member_workspace_ids?: string[];
}

export const api = {
  health: () => req<Health>("/health"),

  workspaces: {
    list: () => req<Workspace[]>("/workspaces"),
    get: (id: string) => req<Workspace>(`/workspaces/${id}`),
    create: (body: NewWorkspace) => req<Workspace>("/workspaces", { method: "POST", body: json(body) }),
    update: (id: string, body: Partial<NewWorkspace>) => req<Workspace>(`/workspaces/${id}`, { method: "PATCH", body: json(body) }),
    remove: (id: string) => req<void>(`/workspaces/${id}`, { method: "DELETE" }),
    stats: (id: string) => req<WorkspaceStats>(`/workspaces/${id}/stats`),
    harvest: (id: string) => req<Job>(`/workspaces/${id}/harvest`, { method: "POST" }),
    fetchOA: (id: string, limit = 40) => req<Job>(`/workspaces/${id}/fetch-oa${qs({ limit })}`, { method: "POST" }),
    profile: (id: string) => req<Profile>(`/workspaces/${id}/profile`),
    seeds: () => req<Seed[]>("/seeds"),
    loadSeed: (file: string) => req<Workspace>(`/seeds/${encodeURIComponent(file)}`, { method: "POST" }),
  },

  library: {
    list: (workspaceId: string, f: { q?: string; oa?: string; fulltext?: string; sort?: string; limit?: number; offset?: number } = {}) =>
      req<{ total: number; items: Publication[] }>(`/workspaces/${workspaceId}/publications${qs(f)}`),
    remove: (workspaceId: string, pid: string) => req<void>(`/workspaces/${workspaceId}/publications/${pid}`, { method: "DELETE" }),
    fetchOne: (workspaceId: string, pid: string) => req<Job>(`/workspaces/${workspaceId}/publications/${pid}/fetch`, { method: "POST" }),
    addDoi: (workspaceId: string, doi: string) =>
      req<{ publication_id: string; job: Job }>(`/workspaces/${workspaceId}/sources`, { method: "POST", body: json({ doi }) }),
    addUrl: (workspaceId: string, url: string) =>
      req<{ publication_id: string }>(`/workspaces/${workspaceId}/sources`, { method: "POST", body: json({ url }) }),
    upload: (workspaceId: string, file: File) => {
      const fd = new FormData();
      fd.append("file", file);
      return req<{ publication_id: string; job: Job }>(`/workspaces/${workspaceId}/sources/upload`, { method: "POST", body: fd });
    },
    search: (workspaceId: string, q: string, k = 10) => req<SearchHit[]>(`/workspaces/${workspaceId}/search${qs({ q, k })}`),
  },

  ask: (workspaceId: string, question: string, allowAcquire = true) =>
    req<AskResponse>(`/workspaces/${workspaceId}/ask`, { method: "POST", body: json({ question, allow_acquire: allowAcquire }) }),

  jobs: {
    list: (workspaceId?: string) => req<Job[]>(`/jobs${qs({ workspace_id: workspaceId })}`),
    get: (id: string) => req<Job>(`/jobs/${id}`),
  },

  authors: {
    search: (name: string) => req<AuthorCandidate[]>(`/authors/search${qs({ name })}`),
  },

  papers: {
    get: (pid: string) => req<PaperDetail>(`/papers/${pid}`),
    chunks: (pid: string, page?: number) => req<Chunk[]>(`/papers/${pid}/chunks${qs({ page })}`),
    pdfUrl: (pid: string) => `/api/papers/${pid}/pdf`,
  },

  figures: {
    search: (query: string, workspaceId?: string) =>
      req<FigureHit[]>("/figures/search", { method: "POST", body: json({ query, workspace_id: workspaceId || null }) }),
    searchImage: (file: File, workspaceId?: string) => {
      const fd = new FormData();
      fd.append("file", file);
      return req<FigureHit[]>(`/figures/search-image${qs({ workspace_id: workspaceId })}`, { method: "POST", body: fd });
    },
  },

  claims: {
    check: (text: string, workspaceId?: string) =>
      req<ClaimVerdict>("/claims/check", { method: "POST", body: json({ text, workspace_id: workspaceId || null }) }),
    list: () => req<(ClaimVerdict & { evidence?: unknown })[]>("/claims"),
    get: (id: string) => req<ClaimVerdict>(`/claims/${id}`),
  },
};
