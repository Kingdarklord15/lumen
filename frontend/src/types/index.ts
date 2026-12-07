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
  kind: "harvest" | "fetch_oa" | "ingest_upload" | "refresh" | "review";
  params: Record<string, unknown>;
  status: "queued" | "running" | "done" | "failed";
  progress: number;
  log: string;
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
  step: "search" | "assess" | "discover" | "fetch" | "ingest" | "answer" | "evaluate" | "decompose" | "acquire";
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
}

export interface AskResponse {
  question: string;
  answer: string;
  citations: Citation[];
  faithfulness: { score: number; supported: number; total: number; unsupported: string[]; insufficient: boolean; verdict: string };
  newly_ingested: string[];
  trace: AgentTraceStep[];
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
  embedder: string;
  contact_email_set: boolean;
}

export interface Seed {
  file: string;
  name: string;
  type: WorkspaceType;
  description: string;
}
