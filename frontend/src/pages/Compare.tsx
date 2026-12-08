import { useEffect, useState } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { Chat } from "../components/Chat";
import { ErrorBox, FulltextChip, PaperLink, Spinner } from "../components/common";
import { useAsync } from "../hooks/useAsync";
import { api } from "../services/api";
import type { Comparison } from "../types";

const MAX = 6;

export default function Compare() {
  const { id = "" } = useParams();
  const [params, setParams] = useSearchParams();
  const [selected, setSelected] = useState<{ id: string; title: string }[]>([]);
  const [q, setQ] = useState("");
  const [query, setQuery] = useState("");
  const [result, setResult] = useState<Comparison | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [convId, setConvId] = useState<string | null>(null);
  const lib = useAsync(() => api.library.list(id, { q: query, sort: "cited", limit: 25 }), [id, query]);

  // ?ids=a,b,c preselects papers (e.g. from Trend Radar)
  useEffect(() => {
    const ids = (params.get("ids") || "").split(",").filter(Boolean).slice(0, MAX);
    if (!ids.length) return;
    Promise.all(ids.map((pid) => api.papers.get(pid).then((p) => ({ id: p.id, title: p.title })).catch(() => null)))
      .then((ps) => setSelected(ps.filter((p): p is { id: string; title: string } => !!p)));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [id]);

  const toggle = (p: { id: string; title: string }) => {
    setResult(null);
    setConvId(null);
    setSelected((s) => (s.some((x) => x.id === p.id) ? s.filter((x) => x.id !== p.id) : s.length >= MAX ? s : [...s, p]));
  };

  const run = async () => {
    setBusy(true);
    setError(null);
    setConvId(null);
    setParams({ ids: selected.map((s) => s.id).join(",") }, { replace: true });
    try { setResult(await api.insights.compare(id, selected.map((s) => s.id))); } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  };

  return (
    <div className="stack" style={{ gap: 18 }}>
      <div>
        <h1>Compare &amp; chat</h1>
        <span className="subtle">Pick 2–{MAX} papers to see them side by side (problem, approach, data, results, limitations), each cell backed by a passage. Then chat with just those papers.</span>
      </div>

      <div className="grid" style={{ gridTemplateColumns: "minmax(0, 1fr) 320px", alignItems: "start" }}>
        <div className="card stack">
          <form className="row" onSubmit={(e) => { e.preventDefault(); setQuery(q); }}>
            <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Find papers in this workspace" style={{ flex: 1 }} />
            <button type="submit">Search</button>
          </form>
          {lib.loading && !lib.data ? <Spinner /> : null}
          <div className="pick-list">
            {(lib.data?.items ?? []).map((p) => {
              const on = selected.some((s) => s.id === p.id);
              return (
                <label key={p.id} className={`pick ${on ? "on" : ""}`}>
                  <input type="checkbox" checked={on} onChange={() => toggle({ id: p.id, title: p.title })} style={{ width: "auto" }}
                    disabled={!on && selected.length >= MAX} />
                  <span style={{ flex: 1 }}>{p.title} <span className="small faint">{p.year} · {p.cited_by_count} cites</span></span>
                  <FulltextChip state={p.fulltext_state} />
                </label>
              );
            })}
          </div>
        </div>
        <div className="card stack" style={{ position: "sticky", top: 20 }}>
          <strong>Selected ({selected.length}/{MAX})</strong>
          {selected.length === 0 ? <span className="small faint">Tick papers on the left.</span> : null}
          {selected.map((s, i) => (
            <div key={s.id} className="row small" style={{ gap: 6, flexWrap: "nowrap" }}>
              <span className="chip accent">P{i + 1}</span><span style={{ flex: 1 }}>{s.title}</span>
              <button className="ghost small" onClick={() => toggle(s)} aria-label="Remove">✕</button>
            </div>
          ))}
          <button className="primary" disabled={selected.length < 2 || busy} onClick={run}>{busy ? <Spinner /> : null} Compare</button>
        </div>
      </div>
      <ErrorBox error={error} />

      {result ? (
        <>
          <div className="card" style={{ overflowX: "auto" }}>
            <table className="compare">
              <thead>
                <tr><th style={{ width: 120 }} />{result.papers.map((p, i) => (
                  <th key={p.id}><span className="chip accent">P{i + 1}</span> <PaperLink id={p.id} title={p.title} />
                    <div className="small faint">{p.year} · {p.cited_by_count} cites{p.fulltext ? "" : " · abstract only"}</div></th>
                ))}</tr>
              </thead>
              <tbody>
                {result.aspects.map((a) => (
                  <tr key={a}>
                    <th>{a}</th>
                    {result.papers.map((p) => {
                      const c = result.cells[p.id]?.[a];
                      return (
                        <td key={p.id}>
                          {c?.text ? <>{c.text} {c.page ? <Link className="small link" to={`/paper/${p.id}?page=${c.page}`} title={c.quote}>p. {c.page}</Link> : <span className="small faint" title={c.quote}>abstract</span>}</> : <span className="faint">—</span>}
                        </td>
                      );
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="card"><h3>How they compare</h3><p style={{ margin: 0 }}>{result.synthesis}</p></div>
          <div className="stack">
            <h2 style={{ margin: 0 }}>Chat with these {result.papers.length} papers</h2>
            <Chat key={result.papers.map((p) => p.id).join()} workspaceId={id} conversationId={convId} scope={result.papers.map((p) => p.id)} onConversation={setConvId}
              placeholder="e.g. Which of these handles long tasks best, and why?" />
          </div>
        </>
      ) : null}
    </div>
  );
}
