export type WorkspaceType = "researcher" | "topic" | "lab" | "library" | "patent_watch";
export type RefreshSchedule = "off" | "weekly" | "monthly";
export type FulltextState = "not_attempted" | "no_oa_copy" | "download_failed" | "parse_failed" | "ingested";

export interface VerificationRules {
  name_variants: string[];
  author_ids: string[];
  affiliations: string[];
  institution_ids: string[];
  collaborators: string[];
  domain_topics: string[];
  negative_terms: string[];
  active_years: number[] | null;
  score_cutoff: number;
  min_similarity: number;
}

export interface Workspace {
  id: string;
  name: string;
  type: WorkspaceType;
  description: string;
  seed: Record<string, unknown>;
  rules: VerificationRules;
  domain_prompt: string;
  refresh_schedule: RefreshSchedule;
  last_refreshed_at: number | null;
  created_at: number;
  paper_count?: number;
  fulltext_count?: number;
  stats?: WorkspaceStats;
  job?: Job | null;
}

export interface WorkspaceStats {
  papers: number;
  fulltext: number;
  open_access: number;
  citations: number;
  figures: number;
  chunks: number;
  by_year: { year: number; n: number }[];
  fulltext_states: Partial<Record<FulltextState, number>>;
}

export interface PaperAuthor {
  name: string;
  openalex_id: string | null;
  institutions: string[];
}

export interface Publication {
  id: string;
  doi: string | null;
  openalex_id: string | null;
  title: string;
  abstract: string;
  year: number | null;
  venue: string;
  authors: PaperAuthor[];
  concepts: string[];
  cited_by_count: number;
  oa_status: string;
  oa_pdf_url: string | null;
  fulltext_state: FulltextState;
  source_api: string;
  verification_score?: number | null;
  added_by?: "harvest" | "user" | "agent" | "seed";
  added_at?: number;
}

export interface PaperDetail extends Publication {
  pages: { page: number; chunks: number; sections: string }[];
  figures: FigureHit[];
  workspaces: { id: string; name: string }[];
}

export interface Chunk {
  id: string;
  seq: number;
  page: number;
  section: string;
  text: string;
}

export interface Job {
  id: string;
  workspace_id: string | null;
  kind: "harvest" | "fetch_oa" | "ingest_upload" | "refresh" | "review" | "reindex";
  params: Record<string, unknown>;
  status: "queued" | "running" | "done" | "failed";
  progress: number;
  log?: string;                     // only when one job is requested, not in lists
  result: Record<string, unknown> | null;
  created_at: number;
  started_at: number | null;
  finished_at: number | null;
}

export interface AuthorCandidate {
  openalex_id: string;
  name: string;
  alternatives: string[];
  institutions: string[];
  institution_ids: string[];
  works_count: number;
  cited_by_count: number;
  h_index: number | null;
  years_active: [number, number] | null;
  top_topics: string[];
}

export interface SearchHit {
  unit_id: string;
  publication_id: string;
  title: string;
  year: number | null;
  doi: string | null;
  page: number | null;
  section: string;
  text: string;
  score: number;
  dense: number;
  is_fulltext: boolean;
}

export interface AgentTraceStep {
  step: "plan" | "search" | "assess" | "discover" | "fetch" | "ingest" | "answer" | "evaluate" | "decompose" | "acquire";
  detail: string;
  ms: number;
  [key: string]: unknown;
}

export interface Citation {
  tag: string;
  publication_id: string;
  title: string;
  year: number | null;
  doi: string | null;
  page: number | null;
  section: string;
  quote: string;
  is_fulltext: boolean;
  used: boolean;
  new: boolean;
  score?: number;
  rerank?: number | null;
}

export interface AskResponse {
  question: string;
  answer: string;
  citations: Citation[];
  faithfulness: { score: number; supported: number; total: number; unsupported: string[]; insufficient: boolean; verdict: string };
  newly_ingested: string[];
  trace: AgentTraceStep[];
  retrieval?: RetrievalInfo;
  conversation_id?: string | null;
  message_id?: string | null;
}

export interface QueryPlanInfo {
  original: string;
  standalone: string;
  variants: string[];
  hypothetical: string;
  method: "llm" | "heuristic" | "none";
}

export interface RetrievalInfo {
  plan: QueryPlanInfo;
  embedder: string;
  reranker: string;
  llm: string;
  scope: string[];
}

export interface Conversation {
  id: string;
  workspace_id: string;
  title: string;
  scope: string[];
  created_at: number;
  updated_at: number;
  n_messages?: number;
  messages?: ChatMessage[];
}

export interface ChatMessage {
  id: string;
  conversation_id: string;
  role: "user" | "assistant";
  content: string;
  payload: Partial<Pick<AskResponse, "citations" | "faithfulness" | "newly_ingested" | "trace" | "retrieval">>;
  created_at: number;
}

export type StreamEvent =
  | { type: "start"; conversation_id: string | null; scope: string[] }
  | ({ type: "trace" } & AgentTraceStep)
  | { type: "citations"; citations: Citation[] }
  | { type: "delta"; text: string }
  | { type: "reset" }
  | { type: "done"; result: AskResponse }
  | { type: "error"; message: string };

export interface TrendTerm {
  term: string;
  source: "topic" | "phrase";
  recent: number;
  prior: number;
  share_recent: number;
  share_prior: number;
  growth: number;
  momentum: number;
  first_year: number;
  total: number;
  series: { year: number; count: number }[];
  papers: { id: string; title: string; year: number; cited_by_count: number }[];
}

export interface TrendRadar {
  enough_data: boolean;
  papers: number;
  message?: string;
  windows?: { recent: [number, number]; prior: [number, number]; recent_papers: number; prior_papers: number };
  volume?: { year: number; count: number }[];
  rising?: TrendTerm[];
  emerging?: TrendTerm[];
  declining?: TrendTerm[];
  steady?: TrendTerm[];
  hot_papers?: { id: string; title: string; year: number; venue: string | null; cited_by_count: number; velocity: number; doi: string | null }[];
  partial_year?: number;
}

export interface ReviewRef { n: number; id: string; authors: string; year: number | null; title: string; venue: string | null; doi: string | null }

export interface ReviewData {
  overview: string;
  sections: { title: string; papers: number; years: [number, number] | null; key_papers: ReviewRef[]; terms: string[]; body: string }[];
  gaps: { text: string; publication_id: string; title: string; year: number | null; page: number | null; strength: number; ref: number }[];
  combinations: { a: string; b: string; together: number; expected: number; a_papers: number; b_papers: number }[];
  thin: { theme: string; reason: string; papers: number }[];
  opportunities: { question: string; why: string; type: string }[];
  references: ReviewRef[];
  llm: string;
}

export interface Review {
  id: string;
  workspace_id: string;
  version: number;
  content_md: string;
  diff_from_prev: string;
  created_at: number;
  data: ReviewData;
}

export type ExplainLevel = "beginner" | "student" | "expert";

export interface Explanation {
  publication_id: string;
  title: string;
  year: number | null;
  level: ExplainLevel;
  source: string;
  method: "llm" | "extractive";
  model: string;
  tldr: string;
  summary: string;
  analogy?: string;
  key_ideas: string[];
  method_text?: string;
  findings: string[];
  limitations: string[];
  glossary: { term: string; definition: string }[];
  questions: string[];
  trail: { items: { step: number; publication_id: string | null; title: string; year: number | null; cited_by_count: number; doi: string | null; why: string }[]; note: string };
  related: { publication_id: string; title: string; year: number | null; shared: number }[];
  cached: boolean;
  [key: string]: unknown;
}

export interface CompareCell { text: string; quote: string; page: number | null; section: string; is_fulltext: boolean }

export interface Comparison {
  papers: { id: string; title: string; year: number | null; venue: string | null; doi: string | null; fulltext: boolean; cited_by_count: number }[];
  aspects: string[];
  cells: Record<string, Record<string, CompareCell>>;
  synthesis: string;
  method: string;
}

export interface FigureHit {
  id: string;
  publication_id: string;
  page: number;
  label: string;
  caption: string;
  paper_title?: string;
  year?: number | null;
  doi?: string | null;
  score?: number;
  image_url: string;
}

export type Verdict = "Supported" | "Contradicted" | "Mixed" | "No evidence";

export interface ClaimEvidence {
  publication_id: string;
  title: string;
  year: number | null;
  doi: string | null;
  page: number | null;
  is_fulltext: boolean;
  stance: "support" | "contradict";
  confidence: number;
  quote: string;
}

export interface ClaimVerdict {
  id: string;
  text: string;
  verdict: Verdict;
  claims: { claim: string; verdict: Verdict; evidence: ClaimEvidence[] }[];
  workspace_id?: string;
  trace?: AgentTraceStep[];
  created_at?: number;
}

export interface Profile {
  workspace: { id: string; name: string; type: WorkspaceType; description: string };
  affiliations: string[];
  metrics: { papers: number; citations: number; h_index: number; first_year: number | null; last_year: number | null; fulltext: number };
  timeline: { year: number; papers: number; citations: number }[];
  top_papers: { id: string; title: string; year: number | null; venue: string; cited_by_count: number; doi: string | null; fulltext_state: FulltextState }[];
  coauthors: { name: string; papers: number; last_year: number | null; institution: string | null }[];
  topics: { name: string; papers: number }[];
  venues: { name: string; papers: number }[];
}

export interface Health {
  ok: boolean;
  llm: string;
  llm_model?: string | null;
  llm_problem: string;              // what to do when the AI model can't be used; "" when it works
  embedder: string | null;          // null while the search models are loading
  reranker: string | null;
  query_rewrite?: boolean;
  contact_email_set: boolean;
}

export interface Seed {
  file: string;
  name: string;
  type: WorkspaceType;
  description: string;
}
