import { Fragment, useState } from "react";
import { useParams } from "react-router-dom";
import { DoiLink, ErrorBox, NewBadge, PaperLink, Spinner } from "../components/common";
import { AgentTrace } from "../components/modules";
import { useWorkspace } from "../context/WorkspaceContext";
import { api } from "../services/api";
import type { AskResponse } from "../types";

function AnswerText({ text, onCite }: { text: string; onCite: (tag: string) => void }) {
  const parts = text.split(/(\[E\d+(?:\s*,\s*E\d+)*\])/g);
  return (
    <div className="answer">
      {parts.map((p, i) => {
        const tags = p.match(/E\d+/g);
        if (/^\[E\d+/.test(p) && tags) {
          return <Fragment key={i}>{tags.map((t) => <span key={t} className="cite" onClick={() => onCite(t)}>{t.slice(1)}</span>)}</Fragment>;
        }
        return <Fragment key={i}>{p}</Fragment>;
      })}
    </div>
  );
}

export default function Ask() {
  const { id = "" } = useParams();
  const { active } = useWorkspace();
  const [q, setQ] = useState("");
  const [acquire, setAcquire] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [history, setHistory] = useState<AskResponse[]>([]);
  const [focus, setFocus] = useState<string | null>(null);

  const submit = async (e: { preventDefault(): void }) => {
    e.preventDefault();
    if (!q.trim()) return;
    setBusy(true);
    setError(null);
    try {
      const r = await api.ask(id, q.trim(), acquire);
      setHistory((h) => [r, ...h]);
      setQ("");
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="stack" style={{ gap: 18 }}>
      <div>
        <h1>Ask {active?.name ?? "this workspace"}</h1>
        <span className="subtle">Answers come only from the workspace's papers, with page citations. If the library lacks evidence, Lumen finds and reads new open-access papers first.</span>
      </div>
      <form className="card stack" onSubmit={submit}>
        <textarea value={q} onChange={(e) => setQ(e.target.value)} placeholder="Ask a research question…" rows={3}
          onKeyDown={(e) => { if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) submit(e); }} />
        <div className="row">
          <label className="row small subtle" style={{ gap: 6, cursor: "pointer" }}>
            <input type="checkbox" checked={acquire} onChange={(e) => setAcquire(e.target.checked)} style={{ width: "auto" }} />
            Let Lumen fetch new open-access papers when evidence is weak
          </label>
          <span className="spacer" />
          <button className="primary" type="submit" disabled={busy}>{busy ? <Spinner /> : null} Ask</button>
        </div>
        {busy && acquire ? <span className="small faint">Searching… an acquire round can take a minute while papers download.</span> : null}
      </form>
      <ErrorBox error={error} />

      {history.map((r, idx) => (
        <div key={idx} className="grid" style={{ gridTemplateColumns: "minmax(0, 2fr) minmax(0, 1fr)" }}>
          <div className="card stack">
            <div className="subtle small">{r.question}</div>
            <AnswerText text={r.answer} onCite={(t) => setFocus(`${idx}-${t}`)} />
            <div className="row small">
              <span className={`chip ${r.faithfulness.verdict === "ok" ? "good" : r.faithfulness.insufficient ? "" : "warn"}`}>
                {r.faithfulness.insufficient ? "Insufficient evidence" : `Faithfulness ${(r.faithfulness.score * 100).toFixed(0)}%`}
              </span>
              {r.newly_ingested.length ? <span className="chip accent">{r.newly_ingested.length} paper(s) newly ingested</span> : null}
            </div>
            {r.faithfulness.unsupported.length ? (
              <details className="small"><summary className="subtle" style={{ cursor: "pointer" }}>Sentences not backed by the cited passages</summary>
                <ul>{r.faithfulness.unsupported.map((s, i) => <li key={i}>{s}</li>)}</ul></details>
            ) : null}
            <div className="divider" />
            <h3>Sources</h3>
            <div className="stack" style={{ gap: 10 }}>
              {r.citations.filter((c) => c.used || r.citations.every((x) => !x.used)).map((c) => (
                <div key={c.tag} className="stack" style={{ gap: 4, outline: focus === `${idx}-${c.tag}` ? "2px solid var(--accent-soft)" : "none", borderRadius: 6 }}>
                  <div className="row small" style={{ gap: 6 }}>
                    <span className="cite">{c.tag.slice(1)}</span>
                    <PaperLink id={c.publication_id} title={c.title} page={c.page} />
                    {c.new ? <NewBadge /> : null}
                    <span className="faint">{c.year ?? ""} · {c.page ? `p. ${c.page}` : "abstract"}</span>
                    <DoiLink doi={c.doi} />
                  </div>
                  <div className="quote">{c.quote}</div>
                </div>
              ))}
            </div>
          </div>
          <div className="card">
            <h3>Agent trace</h3>
            <AgentTrace steps={r.trace} />
          </div>
        </div>
      ))}
    </div>
  );
}
