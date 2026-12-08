import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { DoiLink, Empty, ErrorBox, FulltextChip, NewBadge, PaperLink, Spinner } from "../components/common";
import { useAsync } from "../hooks/useAsync";
import { api } from "../services/api";

const PAGE = 50;

export default function Library() {
  const { id = "" } = useParams();
  const [q, setQ] = useState("");
  const [query, setQuery] = useState("");
  const [oa, setOa] = useState("");
  const [fulltext, setFulltext] = useState("");
  const [sort, setSort] = useState("year");
  const [offset, setOffset] = useState(0);
  const [queued, setQueued] = useState<Set<string>>(new Set());
  const lib = useAsync(() => api.library.list(id, { q: query, oa, fulltext, sort, limit: PAGE, offset }), [id, query, oa, fulltext, sort, offset]);

  const fetchOne = async (pid: string) => {
    await api.library.fetchOne(id, pid);
    setQueued((s) => new Set(s).add(pid));
  };
  const remove = async (pid: string) => {
    await api.library.remove(id, pid);
    lib.reload();
  };

  return (
    <div className="stack">
      <div className="page-head">
        <div><h1>Library</h1><span className="subtle">{lib.data ? `${lib.data.total.toLocaleString()} papers` : ""}</span></div>
      </div>
      <form className="row" onSubmit={(e) => { e.preventDefault(); setOffset(0); setQuery(q); }}>
        <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Filter by title, abstract or author" style={{ flex: 1, minWidth: 220 }} />
        <select value={oa} onChange={(e) => { setOffset(0); setOa(e.target.value); }} style={{ width: 170 }} aria-label="Open-access status">
          <option value="">Any access</option><option value="gold">Gold OA</option><option value="green">Green OA</option>
          <option value="hybrid">Hybrid</option><option value="bronze">Bronze</option><option value="closed">Closed</option><option value="unknown">Unknown</option>
        </select>
        <select value={fulltext} onChange={(e) => { setOffset(0); setFulltext(e.target.value); }} style={{ width: 180 }} aria-label="Full-text state">
          <option value="">Any full-text state</option><option value="ingested">Full text</option><option value="not_attempted">Abstract only</option>
          <option value="no_oa_copy">No OA copy</option><option value="download_failed">Download failed</option><option value="parse_failed">Parse failed</option>
        </select>
        <select value={sort} onChange={(e) => setSort(e.target.value)} style={{ width: 150 }} aria-label="Sort">
          <option value="year">Newest</option><option value="cited">Most cited</option><option value="added">Recently added</option><option value="score">Verification score</option>
        </select>
        <button type="submit">Filter</button>
      </form>
      <ErrorBox error={lib.error} />
      {lib.loading && !lib.data ? <Spinner /> : null}
      {lib.data && lib.data.items.length === 0 ? <div className="card"><Empty title="No papers match">Try clearing the filters, or add sources on the Sources & Jobs page.</Empty></div> : null}
      {lib.data && lib.data.items.length > 0 ? (
        <div className="card" style={{ padding: 0 }}>
          <table>
            <thead><tr><th>Paper</th><th>Year</th><th>Cited</th><th>Access</th><th>Full text</th><th /></tr></thead>
            <tbody>
              {lib.data.items.map((p) => (
                <tr key={p.id}>
                  <td style={{ maxWidth: 520 }}>
                    <div className="row" style={{ gap: 6 }}>
                      <PaperLink id={p.id} title={p.title} />
                      {p.added_by === "agent" ? <NewBadge /> : null}
                    </div>
                    <div className="small subtle">{p.authors.slice(0, 4).map((a) => a.name).join(", ")}{p.authors.length > 4 ? " et al." : ""}</div>
                    <div className="row small" style={{ gap: 8 }}>
                      <span className="faint">{p.venue}</span>
                      <DoiLink doi={p.doi} />
                      {p.verification_score != null ? <span className="faint" title="Verification score">score {p.verification_score.toFixed(2)}</span> : null}
                    </div>
                  </td>
                  <td>{p.year ?? "—"}</td>
                  <td>{p.cited_by_count}</td>
                  <td><span className="chip">{p.oa_status}</span></td>
                  <td><FulltextChip state={p.fulltext_state} /></td>
                  <td style={{ whiteSpace: "nowrap" }}>
                    <Link className="btn ghost" to={`/paper/${p.id}/explain?w=${id}`}>Explain</Link>
                    {p.fulltext_state !== "ingested" ? (
                      <button className="ghost" disabled={queued.has(p.id)} onClick={() => fetchOne(p.id)}>{queued.has(p.id) ? "Queued" : "Fetch full text"}</button>
                    ) : null}
                    <button className="ghost danger" onClick={() => remove(p.id)} title="Remove from this workspace">Remove</button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}
      {lib.data && lib.data.total > PAGE ? (
        <div className="row">
          <button disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - PAGE))}>Previous</button>
          <span className="small subtle">{offset + 1}–{Math.min(offset + PAGE, lib.data.total)} of {lib.data.total}</span>
          <button disabled={offset + PAGE >= lib.data.total} onClick={() => setOffset(offset + PAGE)}>Next</button>
        </div>
      ) : null}
    </div>
  );
}
