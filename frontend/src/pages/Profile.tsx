import { Link, useParams } from "react-router-dom";
import { Bars, DoiLink, ErrorBox, FulltextChip, PaperLink, Spinner, Stat } from "../components/common";
import { useAsync } from "../hooks/useAsync";
import { api } from "../services/api";

/** ScholarLens: an AI profile of one researcher. */
export default function Profile() {
  const { id = "" } = useParams();
  const p = useAsync(() => api.workspaces.profile(id), [id]);
  if (p.loading && !p.data) return <Spinner />;
  if (p.error || !p.data) return <ErrorBox error={p.error ?? "No profile"} />;
  const d = p.data;
  return (
    <div className="stack" style={{ gap: 18 }}>
      <div className="page-head">
        <div>
          <h1>{d.workspace.name}</h1>
          <span className="subtle">{d.affiliations.slice(0, 3).join(" · ") || d.workspace.description}</span>
        </div>
        <Link className="btn primary" to={`/w/${id}/ask`}>Ask this researcher's work</Link>
      </div>

      <div className="grid grid-4">
        <Stat label="Papers" value={d.metrics.papers} />
        <Stat label="Citations" value={d.metrics.citations.toLocaleString()} />
        <Stat label="h-index (this library)" value={d.metrics.h_index} />
        <Stat label="Active" value={d.metrics.first_year ? `${d.metrics.first_year}–${d.metrics.last_year}` : "—"} />
      </div>

      <div className="grid grid-2">
        <div className="card">
          <h3>Timeline · papers per year</h3>
          <Bars data={d.timeline.map((t) => ({ label: String(t.year), value: t.papers }))} />
        </div>
        <div className="card">
          <h3>Citations by publication year</h3>
          <Bars data={d.timeline.map((t) => ({ label: String(t.year), value: t.citations }))} />
        </div>
      </div>

      <div className="grid" style={{ gridTemplateColumns: "minmax(0, 2fr) minmax(0, 1fr)" }}>
        <div className="card">
          <h3>Top papers</h3>
          <div className="stack" style={{ gap: 10 }}>
            {d.top_papers.map((t) => (
              <div key={t.id} className="stack" style={{ gap: 2 }}>
                <PaperLink id={t.id} title={t.title} />
                <div className="row small" style={{ gap: 8 }}>
                  <span className="faint">{t.year} · {t.venue}</span>
                  <span className="subtle">{t.cited_by_count} citations</span>
                  <FulltextChip state={t.fulltext_state} />
                  <DoiLink doi={t.doi} />
                </div>
              </div>
            ))}
          </div>
        </div>
        <div className="stack">
          <div className="card">
            <h3>Frequent co-authors</h3>
            {d.coauthors.length === 0 ? <span className="faint small">None found.</span> : null}
            {d.coauthors.map((c) => (
              <div key={c.name} className="row small" style={{ padding: "3px 0" }}>
                <span>{c.name}</span><span className="spacer" /><span className="subtle">{c.papers} papers{c.last_year ? ` · ${c.last_year}` : ""}</span>
              </div>
            ))}
          </div>
          <div className="card">
            <h3>Topics</h3>
            <div className="row" style={{ gap: 6 }}>
              {d.topics.map((t) => <span key={t.name} className="chip">{t.name} · {t.papers}</span>)}
            </div>
          </div>
          <div className="card">
            <h3>Venues</h3>
            {d.venues.map((v) => <div key={v.name} className="row small" style={{ padding: "2px 0" }}><span>{v.name}</span><span className="spacer" /><span className="subtle">{v.papers}</span></div>)}
          </div>
        </div>
      </div>
    </div>
  );
}
