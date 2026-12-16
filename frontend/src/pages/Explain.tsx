import { useRef } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { DoiLink, ErrorBox, PaperLink, Spinner } from "../components/common";
import { useWorkspace } from "../context/WorkspaceContext";
import { useAsync } from "../hooks/useAsync";
import { api } from "../services/api";
import type { ExplainLevel } from "../types";

const LEVELS: { id: ExplainLevel; label: string; hint: string }[] = [
  { id: "beginner", label: "Beginner", hint: "No background needed" },
  { id: "student", label: "Student", hint: "Knows the basics" },
  { id: "expert", label: "Expert", hint: "Just the gist" },
];

function List({ items }: { items: string[] }) {
  return items.length ? <ul style={{ margin: 0, paddingLeft: 18 }}>{items.map((s, i) => <li key={i} style={{ marginBottom: 4 }}>{s}</li>)}</ul> : <span className="faint small">Not covered.</span>;
}

export default function Explain() {
  const { pid = "" } = useParams();
  const [params, setParams] = useSearchParams();
  const { activeId } = useWorkspace();
  const level = (params.get("level") as ExplainLevel) || "student";
  const wid = params.get("w") || activeId;
  const redo = useRef(false);          // set just before reload() to ask for a new version instead of the saved one
  const ex = useAsync(() => {
    const fresh = redo.current;
    redo.current = false;
    return api.insights.explain(pid, level, wid, fresh);
  }, [pid, level, wid]);
  const e = ex.data;

  return (
    <div className="stack" style={{ gap: 18 }}>
      <div className="page-head">
        <div>
          <div className="small subtle"><Link className="link" to={`/paper/${pid}`}>← Back to the paper</Link></div>
          <h1 style={{ maxWidth: 860 }}>{e?.title ?? "Explain this paper"}</h1>
          {e ? <span className="small faint">Explained from the {e.source}{e.generated_by === "llm" ? ` by ${e.model}` : " (extractive, no AI model)"}{e.cached ? " · saved copy" : ""}</span> : null}
        </div>
        <div className="row">
          <div className="seg">
            {LEVELS.map((l) => (
              <button key={l.id} className={l.id === level ? "on" : ""} title={l.hint}
                onClick={() => setParams({ level: l.id, ...(wid ? { w: wid } : {}) })}>{l.label}</button>
            ))}
          </div>
          <button onClick={() => { redo.current = true; ex.reload(); }} disabled={ex.loading}>Regenerate</button>
        </div>
      </div>
      <ErrorBox error={ex.error} />
      {ex.loading ? <div className="card row subtle"><Spinner /> Reading the paper and writing an explanation… (a local model can take a minute)</div> : null}
      {e && !ex.loading ? (
        <div className="grid with-aside">
          <div className="stack">
            <div className="card tldr"><span className="chip accent">TL;DR</span> <span style={{ fontSize: 15 }}>{e.tldr}</span></div>
            <div className="card stack">
              <h3 style={{ margin: 0 }}>In plain words</h3>
              {e.summary.split(/\n{2,}/).map((p, i) => <p key={i} style={{ margin: 0 }}>{p}</p>)}
              {e.analogy ? <div className="notice" style={{ background: "var(--accent-soft)", color: "var(--accent)" }}>Think of it like this: {e.analogy}</div> : null}
            </div>
            <div className="grid grid-2">
              <div className="card"><h3>Key ideas</h3><List items={e.key_ideas ?? []} /></div>
              <div className="card"><h3>How they did it</h3>{e.method ? <p style={{ margin: 0 }}>{e.method}</p> : <span className="faint small">Not covered.</span>}</div>
              <div className="card"><h3>What they found</h3><List items={e.findings ?? []} /></div>
              <div className="card"><h3>Limitations</h3><List items={e.limitations ?? []} /></div>
            </div>
            {e.glossary?.length ? (
              <div className="card">
                <h3>Glossary</h3>
                <dl className="glossary">
                  {e.glossary.map((g) => <div key={g.term}><dt>{g.term}</dt><dd>{g.definition || <span className="faint">No definition found in the paper.</span>}</dd></div>)}
                </dl>
              </div>
            ) : null}
            {e.questions?.length ? <div className="card"><h3>Questions worth asking next</h3><List items={e.questions} /></div> : null}
          </div>
          <div className="stack sticky">
            <div className="card stack" style={{ gap: 10 }}>
              <h3 style={{ margin: 0 }}>Read these first</h3>
              <span className="small subtle">The foundational works this paper builds on, oldest first.</span>
              {e.trail.items.length ? (
                <ol className="trail">
                  {e.trail.items.map((t) => (
                    <li key={t.step}>
                      {t.publication_id ? <PaperLink id={t.publication_id} title={t.title} /> : <strong>{t.title}</strong>}
                      <div className="small faint">{t.year ?? "n.d."} · {t.cited_by_count.toLocaleString()} citations · {t.why} <DoiLink doi={t.doi} /></div>
                    </li>
                  ))}
                </ol>
              ) : <span className="small faint">{e.trail.note || "No references found."}</span>}
              {e.trail.items.length && e.trail.note ? <span className="small faint">{e.trail.note}</span> : null}
            </div>
            {e.related?.length ? (
              <div className="card stack" style={{ gap: 8 }}>
                <h3 style={{ margin: 0 }}>Related in this workspace</h3>
                {e.related.map((r) => <div key={r.publication_id}><PaperLink id={r.publication_id} title={r.title} /> <span className="small faint">{r.year}</span></div>)}
              </div>
            ) : null}
          </div>
        </div>
      ) : null}
    </div>
  );
}
