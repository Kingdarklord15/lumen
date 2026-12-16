import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import type { FulltextState, Job } from "../types";

export function Spinner() {
  return <span className="spinner" aria-label="loading" />;
}

export function ErrorBox({ error }: { error: string | null | undefined }) {
  return error ? <div className="error">{error}</div> : null;
}

export function Empty({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="empty">
      <h3>{title}</h3>
      {children}
    </div>
  );
}

export function Stat({ label, value }: { label: string; value: ReactNode }) {
  return (
    <div className="card stat">
      <span className="value">{value}</span>
      <span className="label">{label}</span>
    </div>
  );
}

export function NewBadge() {
  return <span className="badge-new" title="Ingested by the agent while answering">NEW</span>;
}

const STATE_LABEL: Record<FulltextState, [string, string]> = {
  ingested: ["Full text", "good"],
  not_attempted: ["Abstract only", ""],
  no_oa_copy: ["No open-access copy", "warn"],
  download_failed: ["Download failed", "bad"],
  parse_failed: ["Parse failed", "bad"],
};

export function FulltextChip({ state }: { state: FulltextState }) {
  const [label, tone] = STATE_LABEL[state] ?? [state, ""];
  return <span className={`chip ${tone}`}>{label}</span>;
}

export const JOB_LABEL: Record<Job["kind"], string> = {
  harvest: "Building workspace",
  fetch_oa: "Fetching open-access full text",
  ingest_upload: "Reading PDF",
  refresh: "Refreshing",
  review: "Writing review",
  reindex: "Updating search index",
};

export function JobProgress({ job, compact = false }: { job: Job | null; compact?: boolean }) {
  if (!job) return null;
  const pct = Math.round((job.progress || 0) * 100);
  return (
    <div className="card flat stack" style={{ gap: 8 }}>
      <div className="row">
        {job.status === "running" || job.status === "queued" ? <Spinner /> : null}
        <strong>{JOB_LABEL[job.kind]}</strong>
        <span className={`chip ${job.status === "done" ? "good" : job.status === "failed" ? "bad" : "accent"}`}>{job.status}</span>
        <span className="spacer" />
        <span className="small subtle">{pct}%</span>
      </div>
      <div className="progress"><div style={{ width: `${pct}%` }} /></div>
      {!compact && job.log ? <pre className="log">{job.log.trim().split("\n").slice(-8).join("\n")}</pre> : null}
    </div>
  );
}

export function Bars({ data, height = 90 }: { data: { label: string; value: number }[]; height?: number }) {
  const max = Math.max(1, ...data.map((d) => d.value));
  return (
    <div>
      <div className="bars" style={{ height }}>
        {data.map((d) => (
          <div key={d.label} title={`${d.label}: ${d.value}`} style={{ height: `${(d.value / max) * 100}%` }} />
        ))}
      </div>
      {data.length > 1 ? (
        <div className="row small faint" style={{ justifyContent: "space-between", marginTop: 4 }}>
          <span>{data[0].label}</span>
          <span>{data[data.length - 1].label}</span>
        </div>
      ) : null}
    </div>
  );
}

export function PaperLink({ id, title, page }: { id: string; title: string; page?: number | null }) {
  return (
    <Link className="link" to={`/paper/${id}${page ? `?page=${page}` : ""}`}>
      {title}
    </Link>
  );
}

export function DoiLink({ doi }: { doi: string | null | undefined }) {
  if (!doi) return null;
  return (
    <a className="link small" href={`https://doi.org/${doi}`} target="_blank" rel="noreferrer">
      doi:{doi}
    </a>
  );
}

export const TYPE_LABEL: Record<string, string> = {
  researcher: "Researcher",
  topic: "Topic",
  lab: "Lab",
  library: "Library",
  patent_watch: "Patent watch",
};
