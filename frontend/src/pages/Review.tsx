import { Fragment, useState } from "react";
import { useParams } from "react-router-dom";
import { DoiLink, Empty, ErrorBox, JobProgress, PaperLink, Spinner } from "../components/common";
import { useWorkspace } from "../context/WorkspaceContext";
import { useAsync } from "../hooks/useAsync";
import { useJob } from "../hooks/useJob";
import { api } from "../services/api";
import type { Review as ReviewT } from "../types";
import { dateTime } from "../utils/time";

/** Paragraphs, "- " bullets, **bold** and [n] reference markers. */
function RichText({ text }: { text: string }) {
  const inline = (s: string, k: string) =>
    s.split(/(\*\*[^*]+\*\*|\[\d+(?:\s*[,–-]\s*\d+)*\])/g).map((p, i) => {
      if (/^\*\*/.test(p)) return <strong key={`${k}${i}`}>{p.slice(2, -2)}</strong>;
      const refs = p.match(/^\[(.+)\]$/)?.[1];
      if (refs) return <Fragment key={`${k}${i}`}>{refs.split(/\s*,\s*/).map((n) => <a key={n} className="cite" href={`#ref-${n.split(/[–-]/)[0]}`}>{n}</a>)}</Fragment>;
      return <Fragment key={`${k}${i}`}>{p}</Fragment>;
    });
  // group consecutive bullet lines into lists; other lines in a block form a paragraph
  const out: JSX.Element[] = [];
  text.split(/\n{2,}/).forEach((b, bi) => {
    let para: string[] = [];
    let items: string[] = [];
    const flush = (k: string) => {
      if (para.length) out.push(<p key={`p${k}`}>{inline(para.join(" "), `p${k}-`)}</p>);
      if (items.length) out.push(<ul key={`u${k}`}>{items.map((l, li) => <li key={li}>{inline(l, `u${k}-${li}-`)}</li>)}</ul>);
      para = [];
      items = [];
    };
    b.split("\n").filter((l) => l.trim()).forEach((l, li) => {
      if (/^\s*[-•]\s/.test(l)) {
        if (para.length) flush(`${bi}-${li}`);
        items.push(l.replace(/^\s*[-•]\s/, ""));
      } else {
        if (items.length) flush(`${bi}-${li}`);
        para.push(l);
      }
    });
    flush(`${bi}-end`);
  });
  return <>{out}</>;
}

function download(rv: ReviewT, name: string) {
  const blob = new Blob([rv.content_md], { type: "text/markdown" });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = `${name.replace(/[^\w -]+/g, "").trim() || "review"} - literature review v${rv.version}.md`;
  a.click();
  URL.revokeObjectURL(a.href);
}

export default function Review() {
  const { id = "" } = useParams();
  const { active } = useWorkspace();
  const state = useAsync(() => api.insights.review(id), [id]);
  const [jobId, setJobId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [versionId, setVersionId] = useState<string>("");
  const picked = useAsync(() => (versionId ? api.insights.reviewVersion(versionId) : Promise.resolve(null)), [versionId]);
  const job = useJob(jobId, (j) => { if (j.status === "done") { setVersionId(""); state.reload(); } });
  const rv = (versionId ? picked.data : state.data?.latest) ?? null;
  const running = job && (job.status === "queued" || job.status === "running");

  const start = async () => {
    setError(null);
    try { setJobId((await api.insights.startReview(id)).id); } catch (e) { setError((e as Error).message); }
  };

  return (
    <div className="stack" style={{ gap: 18 }}>
      <div className="page-head">
        <div>
          <h1>Literature review</h1>
          <span className="subtle">A themed, cited review of {active?.name ?? "this workspace"}, plus the research gaps the papers point to. Regenerate any time; each run is kept as a version.</span>
        </div>
        <div className="row">
          {state.data?.versions.length ? (
            <select value={versionId} onChange={(e) => setVersionId(e.target.value)} style={{ width: 150 }} aria-label="Version">
              <option value="">Latest version</option>
              {state.data.versions.map((v) => <option key={v.id} value={v.id}>Version {v.version}</option>)}
            </select>
          ) : null}
          {rv ? <button onClick={() => download(rv, active?.name ?? "review")}>Download .md</button> : null}
          <button className="primary" onClick={start} disabled={!!running}>{running ? <Spinner /> : null} {rv ? "Update review" : "Write review"}</button>
        </div>
      </div>
      <ErrorBox error={error ?? state.error} />
      <JobProgress job={job} />
      {state.loading && !state.data ? <Spinner /> : null}
      {state.data && !rv && !running ? (
        <div className="card"><Empty title="No review yet">Lumen groups the papers into themes, writes a cited section for each, and lists open questions. It takes a minute or two with a local model.</Empty></div>
      ) : null}
      {rv && !rv.data?.sections ? (
        <div className="notice">This version was saved by an older Lumen and can't be shown here. Click “Update review” to write a new one, or download it as a file.</div>
      ) : null}
      {rv?.data?.sections ? (
        <div className="grid with-aside">
          <div className="card review stack">
            <div className="row small faint">
              <span>Version {rv.version} · {dateTime(rv.created_at)}</span>
              <span className="chip">{rv.data.llm === "none" ? "extractive" : rv.data.llm}</span>
              {rv.diff_from_prev ? <span className="chip accent">{rv.diff_from_prev.split("\n")[0]}</span> : null}
            </div>
            <RichText text={rv.data.overview} />
            {rv.data.sections.map((s, i) => (
              <section key={i} id={`theme-${i}`}>
                <h2>{s.title} {s.years ? <span className="small faint" style={{ fontWeight: 400 }}>{s.years[0]}–{s.years[1]} · {s.papers} papers</span> : null}</h2>
                <RichText text={s.body} />
              </section>
            ))}
            <section id="gaps">
              <h2>Research gaps and opportunities</h2>
              <div className="stack" style={{ gap: 10 }}>
                {rv.data.opportunities.map((o, i) => (
                  <div key={i} className="card flat gap">
                    <div className="row" style={{ gap: 6 }}><span className="chip accent">{o.type}</span><strong>{o.question}</strong></div>
                    <div className="small subtle" style={{ marginTop: 4 }}><RichText text={o.why} /></div>
                  </div>
                ))}
              </div>
              {rv.data.gaps.length ? (
                <>
                  <h3 style={{ marginTop: 18 }}>What authors say is still open</h3>
                  {rv.data.gaps.slice(0, 8).map((g, i) => (
                    <div key={i} className="quote" style={{ marginBottom: 8 }}>
                      {g.text} <a className="cite" href={`#ref-${g.ref}`}>{g.ref}</a>
                      {g.page ? <span className="small faint"> p. {g.page}</span> : null}
                    </div>
                  ))}
                </>
              ) : null}
              {rv.data.combinations.length ? (
                <>
                  <h3 style={{ marginTop: 18 }}>Topics rarely studied together</h3>
                  <table><tbody>{rv.data.combinations.map((c, i) => (
                    <tr key={i}><td><strong>{c.a}</strong> + <strong>{c.b}</strong></td><td className="small">{c.together} papers together</td><td className="small faint">≈{c.expected} expected from how common each is</td></tr>
                  ))}</tbody></table>
                </>
              ) : null}
            </section>
            <section>
              <h2>References</h2>
              <ol className="refs">
                {rv.data.references.map((r) => (
                  <li key={r.n} id={`ref-${r.n}`} value={r.n}>
                    {r.authors} ({r.year ?? "n.d."}). <PaperLink id={r.id} title={r.title} />. <span className="faint">{r.venue}</span> <DoiLink doi={r.doi} />
                  </li>
                ))}
              </ol>
            </section>
          </div>
          <div className="card stack small toc sticky" style={{ gap: 6 }}>
            <strong>Contents</strong>
            {rv.data.sections.map((s, i) => <a key={i} className="link" href={`#theme-${i}`}>{s.title}</a>)}
            <a className="link" href="#gaps">Research gaps</a>
          </div>
        </div>
      ) : null}
    </div>
  );
}
