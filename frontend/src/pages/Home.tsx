import { useEffect, useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import { Spinner, TYPE_LABEL } from "../components/common";
import { useWorkspace } from "../context/WorkspaceContext";
import { useAsync } from "../hooks/useAsync";
import { api } from "../services/api";

type Mode = "researcher" | "topic" | "paper" | "claim" | "figure";

const MODES: { id: Mode; label: string; placeholder: string }[] = [
  { id: "researcher", label: "Researcher", placeholder: "A researcher's name, e.g. Jennifer Doudna" },
  { id: "topic", label: "Topic", placeholder: "A topic, e.g. solid-state electrolytes" },
  { id: "paper", label: "Paper", placeholder: "A DOI or a link to a paper" },
  { id: "claim", label: "Claim", placeholder: "Paste a scientific claim to check" },
  { id: "figure", label: "Figure", placeholder: "Describe a figure, e.g. HRTEM of a twin boundary" },
];

export default function Home() {
  const [mode, setMode] = useState<Mode>("researcher");
  const [q, setQ] = useState("");
  const nav = useNavigate();
  const { workspaces } = useWorkspace();
  const health = useAsync(() => api.health(), []);
  const modelsLoading = !!health.data && (!health.data.embedder || !health.data.reranker);
  const { reload: checkAgain } = health;

  useEffect(() => {            // check again every few seconds until the search models are ready
    if (!modelsLoading) return;
    const timer = window.setInterval(checkAgain, 3000);
    return () => window.clearInterval(timer);
  }, [modelsLoading, checkAgain]);

  const current = MODES.find((m) => m.id === mode)!;

  const submit = (e: FormEvent) => {
    e.preventDefault();
    const v = q.trim();
    if (!v) return;
    const enc = encodeURIComponent(v);
    if (mode === "researcher" || mode === "topic") nav(`/workspaces/new?type=${mode}&q=${enc}`);
    else if (mode === "paper") nav(`/workspaces/new?type=library&q=${enc}`);
    else if (mode === "claim") nav(`/claims?q=${enc}`);
    else nav(`/figures?q=${enc}`);
  };

  return (
    <div>
      <div className="hero">
        <h1>Point Lumen at any slice of the literature</h1>
        <p className="subtle">It finds the papers, reads the open-access full text and answers with page-level citations.</p>
        <form className="searchbar" onSubmit={submit}>
          <input autoFocus value={q} onChange={(e) => setQ(e.target.value)} placeholder={current.placeholder} aria-label="Search" />
          <button className="primary" type="submit">Go</button>
        </form>
        <div className="seg" role="tablist">
          {MODES.map((m) => (
            <button key={m.id} type="button" className={mode === m.id ? "on" : ""} onClick={() => setMode(m.id)}>{m.label}</button>
          ))}
          <button type="button" disabled title="Patent Bridge arrives in a later phase">Patent</button>
        </div>
      </div>

      {health.data && (health.data.llm_problem || !health.data.contact_email_set) ? (
        <div className="notice stack" style={{ marginBottom: 18, gap: 6 }}>
          {health.data.llm_problem ? <span><strong>Answers will be quotes from the papers for now.</strong> {health.data.llm_problem}</span> : null}
          {!health.data.contact_email_set ? <span><strong>Some free PDFs can't be found yet.</strong> Add your email as LUMEN_CONTACT_EMAIL in backend/.env (Unpaywall asks for one).</span> : null}
        </div>
      ) : null}
      {health.error ? <div className="error" style={{ marginBottom: 18 }}>Backend not reachable: start Lumen with <code>run_lumen.bat</code> (backend on port 8765)</div> : null}
      {health.data ? (
        <div className="row small faint" style={{ marginBottom: 18, gap: 6 }}>
          <span>Running on:</span>
          <span className="chip" title="The model that writes answers">{health.data.llm === "none" ? "no AI model" : health.data.llm_model ?? health.data.llm}</span>
          {modelsLoading ? <span className="chip"><Spinner /> loading search models (the first time downloads about 130 MB)</span> : (
            <>
              <span className="chip" title="Finds passages by meaning">{health.data.embedder}</span>
              <span className="chip" title="Re-sorts the best passages">{health.data.reranker}</span>
            </>
          )}
          {health.data.query_rewrite ? <span className="chip" title="Query rewriting, multi-query and HyDE">query rewriting</span> : null}
        </div>
      ) : null}

      <div className="row" style={{ marginBottom: 10 }}>
        <h2 style={{ margin: 0 }}>Recent workspaces</h2>
        <span className="spacer" />
        <Link className="link" to="/workspaces">All workspaces →</Link>
      </div>
      {workspaces.length === 0 ? (
        <div className="card empty">No workspaces yet. Search for a researcher or topic above to build your first one.</div>
      ) : (
        <div className="grid grid-3">
          {workspaces.slice(0, 6).map((w) => (
            <Link key={w.id} to={`/w/${w.id}`} className="card hover stack" style={{ gap: 6 }}>
              <div className="row"><strong>{w.name}</strong><span className="spacer" /><span className="chip">{TYPE_LABEL[w.type]}</span></div>
              <span className="small subtle">{w.paper_count ?? 0} papers · {w.fulltext_count ?? 0} full texts</span>
            </Link>
          ))}
        </div>
      )}
    </div>
  );
}
