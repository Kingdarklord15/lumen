import type {
  AskResponse, AuthorCandidate, Chunk, ClaimVerdict, Comparison, Conversation, ExplainLevel, Explanation, FigureHit,
  Health, Job, PaperDetail, Profile, Publication, Review, SearchHit, Seed, StreamEvent, TrendRadar, Workspace,
  WorkspaceStats, WorkspaceType, RefreshSchedule,
} from "../types";

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

/** Reads that are still on their way. Two parts of the page asking for the same thing share one request. */
const pending = new Map<string, Promise<unknown>>();

function req<T>(path: string, init: RequestInit = {}): Promise<T> {
  if (init.method && init.method !== "GET") {
    pending.clear();                    // something is about to change, so later reads must ask again
    return send<T>(path, init);
  }
  const running = pending.get(path);
  if (running) return running as Promise<T>;
  const started: Promise<T> = send<T>(path, init).finally(() => {
    if (pending.get(path) === started) pending.delete(path);
  });
  pending.set(path, started);
  return started;
}

async function send<T>(path: string, init: RequestInit): Promise<T> {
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

export interface AskOptions {
  allowAcquire?: boolean;
  conversationId?: string | null;
  publicationIds?: string[] | null;
}

/** POST a question and read the server-sent events as they arrive. */
async function askStream(workspaceId: string, question: string, opts: AskOptions, onEvent: (e: StreamEvent) => void,
                         signal?: AbortSignal): Promise<void> {
  const res = await fetch(`/api/workspaces/${workspaceId}/ask/stream`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: json({ question, allow_acquire: opts.allowAcquire ?? true, conversation_id: opts.conversationId ?? null,
                 publication_ids: opts.publicationIds ?? null }),
    signal,
  });
  if (!res.ok || !res.body) {
    let msg = res.statusText;
    try { msg = (await res.json()).detail ?? msg; } catch { /* not json */ }
    throw new ApiError(res.status, msg);
  }
  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buf = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buf += decoder.decode(value, { stream: true });
    let cut;
    while ((cut = buf.indexOf("\n\n")) !== -1) {
      const block = buf.slice(0, cut);
      buf = buf.slice(cut + 2);
      for (const line of block.split("\n")) {
        if (line.startsWith("data:")) {
          try { onEvent(JSON.parse(line.slice(5))); } catch { /* partial or malformed line */ }
        }
      }
    }
  }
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
  askStream,

  conversations: {
    list: (workspaceId: string) => req<Conversation[]>(`/workspaces/${workspaceId}/conversations`),
    get: (id: string) => req<Conversation>(`/conversations/${id}`),
    rename: (id: string, title: string) => req<Conversation>(`/conversations/${id}`, { method: "PATCH", body: json({ title }) }),
    remove: (id: string) => req<void>(`/conversations/${id}`, { method: "DELETE" }),
  },

  insights: {
    trends: (workspaceId: string) => req<TrendRadar>(`/workspaces/${workspaceId}/trends`),
    briefing: (workspaceId: string) => req<{ briefing: string }>(`/workspaces/${workspaceId}/trends/briefing`),
    startReview: (workspaceId: string) => req<Job>(`/workspaces/${workspaceId}/review`, { method: "POST" }),
    review: (workspaceId: string) =>
      req<{ latest: Review | null; versions: { id: string; version: number; created_at: number; change: string }[] }>(`/workspaces/${workspaceId}/review`),
    reviewVersion: (id: string) => req<Review>(`/reviews/${id}`),
    explain: (pid: string, level: ExplainLevel, workspaceId?: string | null, refresh = false) =>
      req<Explanation>(`/papers/${pid}/explain${qs({ level, workspace_id: workspaceId, refresh: refresh ? "true" : undefined })}`),
    compare: (workspaceId: string, publicationIds: string[], aspects?: string[]) =>
      req<Comparison>(`/workspaces/${workspaceId}/compare`, { method: "POST", body: json({ publication_ids: publicationIds, aspects }) }),
  },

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
