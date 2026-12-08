import { useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import { TYPE_LABEL } from "../components/common";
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

      {health.data && (health.data.llm === "none" || !health.data.contact_email_set) ? (
        <div className="notice" style={{ marginBottom: 18 }}>
          {health.data.llm === "none"
            ? health.data.llm_configured === "ollama"
              ? "Ollama isn't reachable: start the Ollama app for written answers (until then answers are extractive quotes). "
              : "No LLM configured: answers are extractive quotes. Set LUMEN_LLM_PROVIDER=ollama (or an API key) in backend/.env for written answers. "
            : ""}
          {!health.data.contact_email_set ? "Set LUMEN_CONTACT_EMAIL so OpenAlex and Unpaywall serve you politely (Unpaywall needs it)." : ""}
        </div>
      ) : null}
      {health.error ? <div className="error" style={{ marginBottom: 18 }}>Backend not reachable: start Lumen with <code>run_lumen.bat</code> (backend on port 8765)</div> : null}
      {health.data ? (
        <div className="row small faint" style={{ marginBottom: 18, gap: 6 }}>
          <span>RAG stack:</span>
          <span className="chip" title="Answer model">{health.data.llm === "none" ? "no LLM" : health.data.llm_model ?? health.data.llm}</span>
          <span className="chip" title="Embeddings">{health.data.embedder}</span>
          <span className="chip" title="Reranker">rerank: {health.data.reranker}</span>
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
