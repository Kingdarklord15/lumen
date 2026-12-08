import { Link, useParams } from "react-router-dom";
import { Bars, Empty, ErrorBox, PaperLink, Spinner } from "../components/common";
import { useWorkspace } from "../context/WorkspaceContext";
import { useAsync } from "../hooks/useAsync";
import { api } from "../services/api";
import type { TrendTerm } from "../types";

export function Sparkline({ values, width = 110, height = 28, tone = "var(--accent)" }: { values: number[]; width?: number; height?: number; tone?: string }) {
  if (values.length < 2) return null;
  const max = Math.max(1, ...values);
  const step = width / (values.length - 1);
  const pts = values.map((v, i) => `${(i * step).toFixed(1)},${(height - 2 - (v / max) * (height - 4)).toFixed(1)}`);
  return (
    <svg width={width} height={height} viewBox={`0 0 ${width} ${height}`} aria-hidden="true" style={{ display: "block" }}>
      <polyline points={`0,${height} ${pts.join(" ")} ${width},${height}`} fill={tone} opacity={0.12} stroke="none" />
      <polyline points={pts.join(" ")} fill="none" stroke={tone} strokeWidth={1.6} strokeLinejoin="round" strokeLinecap="round" />
    </svg>
  );
}

function TermTable({ rows, tone, wid, kind }: { rows: TrendTerm[]; tone: string; wid: string; kind: "rising" | "emerging" | "declining" }) {
  if (!rows.length) return <span className="small faint">Nothing stands out here yet.</span>;
  return (
    <table>
      <thead><tr><th>Subtopic</th><th>Last 10 years</th><th>Papers (before → recent)</th><th>{kind === "emerging" ? "First seen" : "Change"}</th><th>Leading paper</th><th /></tr></thead>
      <tbody>
        {rows.map((r) => (
          <tr key={r.term}>
            <td><strong>{r.term}</strong> <span className="chip" title={r.source === "topic" ? "OpenAlex topic" : "Phrase mined from titles and abstracts"}>{r.source}</span></td>
            <td><Sparkline values={r.series.map((s) => s.count)} tone={tone} /></td>
            <td>{r.prior} → <strong>{r.recent}</strong> <span className="faint small">({Math.round(r.share_prior * 100)}% → {Math.round(r.share_recent * 100)}% of papers)</span></td>
            <td>{kind === "emerging" ? r.first_year : <span className={`chip ${r.growth >= 1 ? "good" : "bad"}`}>×{r.growth.toFixed(1)}</span>}</td>
            <td style={{ maxWidth: 280 }}>{r.papers[0] ? <PaperLink id={r.papers[0].id} title={r.papers[0].title} /> : null}</td>
            <td>{r.papers.length >= 2 ? <Link className="link small" to={`/w/${wid}/compare?ids=${r.papers.map((p) => p.id).join(",")}`}>Compare</Link> : null}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

export default function Trends() {
  const { id = "" } = useParams();
  const { active } = useWorkspace();
  const radar = useAsync(() => api.insights.trends(id), [id]);
  const briefing = useAsync(() => (radar.data?.enough_data ? api.insights.briefing(id) : Promise.resolve({ briefing: "" })), [id, radar.data?.papers]);
  const r = radar.data;

  return (
    <div className="stack" style={{ gap: 18 }}>
      <div className="page-head">
        <div>
          <h1>Trend Radar</h1>
          <span className="subtle">What is gaining attention in {active?.name ?? "this workspace"}, what is brand new, and what is fading, measured by each subtopic's share of papers over time.</span>
        </div>
        <button onClick={radar.reload}>Refresh</button>
      </div>
      <ErrorBox error={radar.error} />
      {radar.loading && !r ? <Spinner /> : null}
      {r && !r.enough_data ? <div className="card"><Empty title="Not enough papers yet">{r.message}</Empty></div> : null}
      {r && r.enough_data ? (
        <>
          <div className="grid" style={{ gridTemplateColumns: "minmax(0, 2fr) minmax(0, 1fr)" }}>
            <div className="card stack">
              <h3 style={{ margin: 0 }}>Briefing</h3>
              {briefing.loading ? <div className="row small subtle"><Spinner /> Writing a short briefing…</div> : <p style={{ margin: 0 }}>{briefing.data?.briefing}</p>}
              <span className="small faint">
                Comparing {r.windows!.recent[0]}–{r.windows!.recent[1]} ({r.windows!.recent_papers} papers) with {r.windows!.prior[0]}–{r.windows!.prior[1]} ({r.windows!.prior_papers} papers).
                {r.partial_year ? ` ${r.partial_year} may be incomplete.` : ""}
              </span>
            </div>
            <div className="card"><h3>Papers per year</h3><Bars data={(r.volume ?? []).map((v) => ({ label: String(v.year), value: v.count }))} /></div>
          </div>

          <div className="card"><h2>Rising</h2><TermTable rows={r.rising ?? []} tone="var(--good)" wid={id} kind="rising" /></div>
          <div className="card"><h2>Emerging <span className="small subtle" style={{ fontWeight: 400 }}>· absent before the recent window</span></h2><TermTable rows={r.emerging ?? []} tone="var(--accent)" wid={id} kind="emerging" /></div>
          <div className="card"><h2>Fading</h2><TermTable rows={r.declining ?? []} tone="var(--bad)" wid={id} kind="declining" /></div>
          <div>
            <div className="card">
              <h2>Hot papers</h2>
              <span className="small subtle">Recent papers ranked by citations per year.</span>
              <table style={{ marginTop: 8 }}>
                <tbody>
                  {(r.hot_papers ?? []).map((h) => (
                    <tr key={h.id}>
                      <td><PaperLink id={h.id} title={h.title} /><div className="small faint">{h.venue} {h.year}</div></td>
                      <td style={{ whiteSpace: "nowrap" }}><strong>{h.velocity}</strong> <span className="small faint">cites/yr</span></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </>
      ) : null}
    </div>
  );
}
