import { useEffect, useState } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { DoiLink, ErrorBox, FulltextChip, Spinner } from "../components/common";
import { FigureGrid } from "../components/modules";
import { useAsync } from "../hooks/useAsync";
import { api } from "../services/api";

export default function Reader() {
  const { pid = "" } = useParams();
  const [params, setParams] = useSearchParams();
  const paper = useAsync(() => api.papers.get(pid), [pid]);
  const pages = paper.data?.pages ?? [];
  const [page, setPage] = useState<number | null>(params.get("page") ? Number(params.get("page")) : null);
  const current = page ?? pages[0]?.page ?? null;
  const chunks = useAsync(() => (current ? api.papers.chunks(pid, current) : Promise.resolve([])), [pid, current]);

  useEffect(() => {
    if (current) setParams({ page: String(current) }, { replace: true });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [current]);

  if (paper.loading && !paper.data) return <Spinner />;
  if (paper.error || !paper.data) return <ErrorBox error={paper.error ?? "Paper not found"} />;
  const p = paper.data;
  const figsHere = p.figures.filter((f) => f.page === current);

  return (
    <div className="stack" style={{ gap: 18 }}>
      <div>
        <h1 style={{ maxWidth: 900 }}>{p.title}</h1>
        <div className="subtle">{p.authors.map((a) => a.name).join(", ")}</div>
        <div className="row small" style={{ marginTop: 6 }}>
          <span className="faint">{p.venue} {p.year}</span>
          <DoiLink doi={p.doi} />
          <FulltextChip state={p.fulltext_state} />
          {p.fulltext_state === "ingested" ? <a className="link" href={api.papers.pdfUrl(p.id)} target="_blank" rel="noreferrer">Open PDF</a> : null}
          <Link className="btn primary" to={`/paper/${p.id}/explain`}>Explain this paper</Link>
          {p.workspaces.map((w) => <Link key={w.id} className="chip" to={`/w/${w.id}/library`}>{w.name}</Link>)}
        </div>
      </div>

      {p.abstract ? <div className="card"><h3>Abstract</h3><p style={{ margin: 0 }}>{p.abstract}</p></div> : null}

      {pages.length === 0 ? (
        <div className="notice">No full text yet{p.fulltext_state === "no_oa_copy" ? ": no legal open-access copy was found." : "."} Searches use the abstract.</div>
      ) : (
        <div className="grid" style={{ gridTemplateColumns: "160px minmax(0, 1fr)" }}>
          <div className="stack" style={{ gap: 4 }}>
            {pages.map((pg) => (
              <button key={pg.page} className={pg.page === current ? "primary" : "ghost"} onClick={() => setPage(pg.page)} style={{ justifyContent: "space-between" }}>
                Page {pg.page} <span className="small">{pg.sections?.split(",")[0]}</span>
              </button>
            ))}
          </div>
          <div className="card stack">
            <div className="row"><h3 style={{ margin: 0 }}>Page {current}</h3><span className="spacer" /><span className="small faint">Text as extracted; page numbers match the PDF.</span></div>
            {chunks.loading ? <Spinner /> : null}
            <div className="reader-page">
              {(chunks.data ?? []).map((c) => (
                <div key={c.id} className="chunk"><span className="chip" style={{ marginRight: 6 }}>{c.section}</span>{c.text}</div>
              ))}
            </div>
            {figsHere.length ? <><h3>Figures on this page</h3><FigureGrid hits={figsHere} /></> : null}
          </div>
        </div>
      )}
      {p.figures.length ? <div className="card"><h3>All figures ({p.figures.length})</h3><FigureGrid hits={p.figures} /></div> : null}
    </div>
  );
}
