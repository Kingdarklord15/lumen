import { useRef, useState } from "react";
import { Link } from "react-router-dom";
import type { AgentTraceStep, AuthorCandidate, ClaimVerdict, FigureHit } from "../types";
import { DoiLink, NewBadge, PaperLink } from "./common";

export function AgentTrace({ steps }: { steps: AgentTraceStep[] }) {
  if (!steps?.length) return null;
  return (
    <div className="trace">
      {steps.map((s, i) => (
        <div key={i} className={`trace-step ${["discover", "fetch", "ingest", "acquire"].includes(s.step) ? "acquire" : ""}`}>
          <strong style={{ textTransform: "capitalize" }}>{s.step}</strong> <span className="subtle">{s.detail}</span>{" "}
          <span className="faint small">{(s.ms / 1000).toFixed(1)}s</span>
        </div>
      ))}
    </div>
  );
}

export function AuthorCandidateCard({ c, selected, onToggle }: { c: AuthorCandidate; selected: boolean; onToggle: () => void }) {
  return (
    <div className={`card hover ${selected ? "selected" : ""}`} style={{ cursor: "pointer" }} onClick={onToggle} role="checkbox" aria-checked={selected}>
      <div className="row">
        <input type="checkbox" checked={selected} readOnly style={{ width: "auto" }} />
        <strong>{c.name}</strong>
        <span className="spacer" />
        <span className="chip">{c.works_count} works</span>
      </div>
      <div className="small subtle" style={{ marginTop: 6 }}>{c.institutions.join(" · ") || "Institution unknown"}</div>
      <div className="small faint" style={{ marginTop: 2 }}>
        {c.years_active ? `Active ${c.years_active[0]}–${c.years_active[1]}` : ""}
        {c.h_index != null ? ` · h-index ${c.h_index}` : ""} · {c.cited_by_count.toLocaleString()} citations
      </div>
      <div className="row" style={{ marginTop: 8, gap: 4 }}>
        {c.top_topics.slice(0, 4).map((t) => <span key={t} className="chip">{t}</span>)}
      </div>
      <div className="faint small" style={{ marginTop: 6 }}>OpenAlex {c.openalex_id}</div>
    </div>
  );
}

export function FigureGrid({ hits }: { hits: FigureHit[] }) {
  return (
    <div className="figure-grid">
      {hits.map((f) => (
        <div key={f.id} className="card figure-card">
          <a href={f.image_url} target="_blank" rel="noreferrer"><img src={f.image_url} alt={f.caption || f.label} loading="lazy" /></a>
          <div className="meta">
            <div className="row" style={{ gap: 6 }}>
              <strong>{f.label}</strong>
              <span className="chip">p. {f.page}</span>
            </div>
            <span className="subtle" title={f.caption}>{f.caption ? f.caption.slice(0, 140) + (f.caption.length > 140 ? "…" : "") : "No caption found"}</span>
            {f.paper_title ? <PaperLink id={f.publication_id} title={f.paper_title} page={f.page} /> : null}
          </div>
        </div>
      ))}
    </div>
  );
}

export function ImageDropSearch({ onFile }: { onFile: (f: File) => void }) {
  const [over, setOver] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  return (
    <div
      className={`dropzone ${over ? "over" : ""}`}
      onClick={() => input.current?.click()}
      onDragOver={(e) => { e.preventDefault(); setOver(true); }}
      onDragLeave={() => setOver(false)}
      onDrop={(e) => {
        e.preventDefault();
        setOver(false);
        const f = e.dataTransfer.files?.[0];
        if (f) onFile(f);
      }}
    >
      Drop an image here, or click to upload, to find similar figures
      <input ref={input} type="file" accept="image/*" hidden onChange={(e) => e.target.files?.[0] && onFile(e.target.files[0])} />
    </div>
  );
}

export function ClaimVerdictCard({ v }: { v: ClaimVerdict }) {
  return (
    <div className="card stack">
      <div className="row">
        <span className={`verdict ${v.verdict}`}>{v.verdict}</span>
        <span className="spacer" />
        {v.workspace_id ? <Link className="link small" to={`/w/${v.workspace_id}/library`}>Evidence library →</Link> : null}
      </div>
      <p style={{ margin: 0, fontSize: 15 }}>“{v.text}”</p>
      {v.claims.map((c, i) => (
        <div key={i} className="card flat stack" style={{ gap: 8 }}>
          <div className="row">
            <span className={`verdict ${c.verdict}`} style={{ fontSize: 12 }}>{c.verdict}</span>
            <span>{c.claim}</span>
          </div>
          {c.evidence.length === 0 ? <span className="small faint">No passage in the library supports or contradicts this claim.</span> : null}
          {c.evidence.slice(0, 4).map((e, j) => (
            <div key={j} className="stack" style={{ gap: 4 }}>
              <div className={`quote ${e.stance}`}>“{e.quote}”</div>
              <div className="row small" style={{ gap: 6 }}>
                <span className={`chip ${e.stance === "support" ? "good" : "bad"}`}>{e.stance === "support" ? "supports" : "contradicts"}</span>
                <PaperLink id={e.publication_id} title={e.title} page={e.page} />
                <span className="faint">{e.year ?? ""}{e.page ? ` · p. ${e.page}` : " · abstract"}</span>
                <DoiLink doi={e.doi} />
              </div>
            </div>
          ))}
        </div>
      ))}
    </div>
  );
}

export { NewBadge };
