import { Fragment, memo, useEffect, useRef, useState } from "react";
import { api } from "../services/api";
import type { AgentTraceStep, AskResponse, ChatMessage, Citation } from "../types";
import { DoiLink, ErrorBox, NewBadge, PaperLink, Spinner } from "./common";
import { AgentTrace } from "./modules";

/** Answer text with clickable [E1] citation markers. */
export function AnswerText({ text, onCite }: { text: string; onCite?: (tag: string) => void }) {
  const parts = text.split(/(\[E\d+(?:\s*,\s*E\d+)*\])/g);
  return (
    <div className="answer">
      {parts.map((p, i) => {
        const tags = p.match(/E\d+/g);
        if (/^\[E\d+/.test(p) && tags) {
          return <Fragment key={i}>{tags.map((t) => <button key={t} type="button" className="cite" title="Show this source" onClick={() => onCite?.(t)}>{t.slice(1)}</button>)}</Fragment>;
        }
        return <Fragment key={i}>{p}</Fragment>;
      })}
    </div>
  );
}

interface Turn {
  key: string;
  question: string;
  answer: string;
  citations: Citation[];
  trace: AgentTraceStep[];
  result?: AskResponse;
  streaming: boolean;
  error?: string;
}

function fromMessages(msgs: ChatMessage[]): Turn[] {
  const turns: Turn[] = [];
  for (let i = 0; i < msgs.length; i++) {
    const m = msgs[i];
    if (m.role !== "user") continue;
    const a = msgs[i + 1]?.role === "assistant" ? msgs[i + 1] : undefined;
    const p = a?.payload ?? {};
    turns.push({
      key: m.id, question: m.content, answer: a?.content ?? "", citations: p.citations ?? [], trace: p.trace ?? [],
      result: a ? ({ question: m.content, answer: a.content, citations: p.citations ?? [], faithfulness: p.faithfulness!,
                    newly_ingested: p.newly_ingested ?? [], trace: p.trace ?? [], retrieval: p.retrieval } as AskResponse) : undefined,
      streaming: false,
    });
  }
  return turns;
}

function Sources({ turnKey, citations, focus }: { turnKey: string; citations: Citation[]; focus: string | null }) {
  const shown = citations.filter((c) => c.used || citations.every((x) => !x.used));
  if (!shown.length) return null;
  return (
    <div className="stack" style={{ gap: 10 }}>
      {shown.map((c) => (
        <div key={c.tag} id={`${turnKey}-${c.tag}`} className="stack" style={{ gap: 4, outline: focus === c.tag ? "2px solid var(--accent-soft)" : "none", borderRadius: 6 }}>
          <div className="row small" style={{ gap: 6 }}>
            <span className="cite">{c.tag.slice(1)}</span>
            <PaperLink id={c.publication_id} title={c.title} page={c.page} />
            {c.new ? <NewBadge /> : null}
            <span className="faint">{c.year ?? ""} · {c.page ? `p. ${c.page}` : "abstract"}</span>
            {c.rerank != null ? <span className="faint" title="Cross-encoder relevance score">rel {c.rerank.toFixed(2)}</span> : null}
            <DoiLink doi={c.doi} />
          </div>
          <div className="quote">{c.quote}</div>
        </div>
      ))}
    </div>
  );
}

/** One question with its answer. `memo` skips finished turns while a new answer is streaming in. */
const TurnView = memo(function TurnView({ t }: { t: Turn }) {
  const [focus, setFocus] = useState<{ tag: string } | null>(null);      // the source that was clicked last
  const [showSources, setShowSources] = useState(false);

  useEffect(() => { if (!t.streaming) setShowSources(true); }, [t.streaming]);
  useEffect(() => {            // scroll to the clicked source (every turn has its own E1, so the id includes the turn)
    if (focus) document.getElementById(`${t.key}-${focus.tag}`)?.scrollIntoView({ behavior: "smooth", block: "nearest" });
  }, [focus, t.key]);
  const r = t.result;
  const plan = r?.retrieval?.plan;
  return (
    <div className="stack" style={{ gap: 10 }}>
      <div className="bubble user">{t.question}</div>
      <div className="card stack">
        {t.answer ? <AnswerText text={t.answer} onCite={(tag) => { setShowSources(true); setFocus({ tag }); }} />
          : t.streaming ? <div className="row subtle small"><Spinner /> {t.trace[t.trace.length - 1]?.detail ?? "Thinking…"}</div>
          : t.error ? null : <span className="subtle small">This question was stopped before it was answered.</span>}
        {t.streaming && t.answer ? <span className="caret" /> : null}
        <ErrorBox error={t.error} />
        {r ? (
          <div className="row small">
            {r.faithfulness ? (
              <span className={`chip ${r.faithfulness.verdict === "ok" ? "good" : r.faithfulness.insufficient ? "" : "warn"}`}
                title="Share of answer sentences backed by the passages they cite">
                {r.faithfulness.insufficient ? "Insufficient evidence" : `Faithfulness ${(r.faithfulness.score * 100).toFixed(0)}%`}
              </span>
            ) : null}
            {r.newly_ingested?.length ? <span className="chip accent">{r.newly_ingested.length} paper(s) newly ingested</span> : null}
            {r.retrieval ? <span className="chip" title="Answer model">{r.retrieval.llm === "none" ? "extractive" : r.retrieval.llm}</span> : null}
          </div>
        ) : null}
        {r?.faithfulness?.unsupported?.length ? (
          <details className="small"><summary className="subtle" style={{ cursor: "pointer" }}>Sentences not backed by the cited passages</summary>
            <ul>{r.faithfulness.unsupported.map((s, i) => <li key={i}>{s}</li>)}</ul></details>
        ) : null}
        {t.citations.length ? (
          <details open={showSources} onToggle={(e) => setShowSources(e.currentTarget.open)}>
            <summary className="subtle small" style={{ cursor: "pointer" }}>Sources ({t.citations.filter((c) => c.used).length || t.citations.length})</summary>
            <div style={{ marginTop: 10 }}><Sources turnKey={t.key} citations={t.citations} focus={focus?.tag ?? null} /></div>
          </details>
        ) : null}
        {plan || t.trace.length ? (
          <details>
            <summary className="subtle small" style={{ cursor: "pointer" }}>How this was answered</summary>
            <div className="stack small" style={{ marginTop: 10, gap: 8 }}>
              {plan && plan.standalone !== plan.original ? <div><strong>Understood as:</strong> {plan.standalone}</div> : null}
              {plan?.variants?.length ? <div><strong>Also searched:</strong> {plan.variants.map((v) => <span key={v} className="chip" style={{ margin: 2 }}>{v}</span>)}</div> : null}
              {plan?.hypothetical ? <div><strong>Hypothetical answer used for search (HyDE):</strong> <span className="subtle">{plan.hypothetical}</span></div> : null}
              {r?.retrieval ? <div className="faint">Embeddings: {r.retrieval.embedder} · Reranker: {r.retrieval.reranker}</div> : null}
              <AgentTrace steps={t.trace} />
            </div>
          </details>
        ) : null}
      </div>
    </div>
  );
});

export function Chat({ workspaceId, conversationId, scope, onConversation, placeholder, allowAcquireDefault = true }: {
  workspaceId: string;
  conversationId: string | null;
  scope?: string[];
  onConversation?: (id: string) => void;
  placeholder?: string;
  allowAcquireDefault?: boolean;
}) {
  const [turns, setTurns] = useState<Turn[]>([]);
  const [q, setQ] = useState("");
  const [acquire, setAcquire] = useState(allowAcquireDefault);
  const [busy, setBusy] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);
  const convRef = useRef<string | null>(conversationId);
  const abort = useRef<AbortController | null>(null);
  const bottom = useRef<HTMLDivElement>(null);
  const scoped = !!scope?.length;

  useEffect(() => {
    if (conversationId && conversationId === convRef.current && turns.length) return; // we just created it
    abort.current?.abort();            // another chat was opened: stop writing the old answer
    convRef.current = conversationId;
    setLoadError(null);
    setTurns([]);
    if (!conversationId) return;
    let current = true;                // becomes false when yet another chat is opened before this one has loaded
    api.conversations.get(conversationId)
      .then((c) => current && setTurns(fromMessages(c.messages ?? [])))
      .catch((e: Error) => current && setLoadError(e.message));
    return () => { current = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [conversationId]);

  useEffect(() => () => abort.current?.abort(), []);

  const patch = (key: string, fn: (t: Turn) => Turn) => setTurns((ts) => ts.map((t) => (t.key === key ? fn(t) : t)));

  const send = async (e?: { preventDefault(): void }) => {
    e?.preventDefault();
    const question = q.trim();
    if (!question || busy) return;
    const key = `t${Date.now()}`;
    setTurns((ts) => [...ts, { key, question, answer: "", citations: [], trace: [], streaming: true }]);
    setQ("");
    setBusy(true);
    abort.current = new AbortController();
    try {
      await api.askStream(workspaceId, question, { allowAcquire: acquire && !scoped, conversationId: convRef.current, publicationIds: scope ?? null },
        (ev) => {
          if (ev.type === "start" && ev.conversation_id && !convRef.current) {
            convRef.current = ev.conversation_id;
            onConversation?.(ev.conversation_id);
          } else if (ev.type === "trace") patch(key, (t) => ({ ...t, trace: [...t.trace, ev] }));
          else if (ev.type === "citations") patch(key, (t) => ({ ...t, citations: ev.citations }));
          else if (ev.type === "delta") patch(key, (t) => ({ ...t, answer: t.answer + ev.text }));
          else if (ev.type === "reset") patch(key, (t) => ({ ...t, answer: "" }));
          else if (ev.type === "done") patch(key, (t) => ({ ...t, answer: ev.result.answer, citations: ev.result.citations, trace: ev.result.trace, result: ev.result, streaming: false }));
          else if (ev.type === "error") patch(key, (t) => ({ ...t, error: ev.message, streaming: false }));
        }, abort.current.signal);
    } catch (err) {
      if ((err as Error).name !== "AbortError") patch(key, (t) => ({ ...t, error: (err as Error).message }));
    } finally {
      patch(key, (t) => ({ ...t, streaming: false }));
      setBusy(false);
      setTimeout(() => bottom.current?.scrollIntoView({ behavior: "smooth", block: "end" }), 50);
    }
  };

  return (
    <div className="stack" style={{ gap: 16 }}>
      <ErrorBox error={loadError} />
      {turns.map((t) => <TurnView key={t.key} t={t} />)}
      <form className="card stack composer" onSubmit={send}>
        <textarea value={q} onChange={(e) => setQ(e.target.value)} rows={turns.length ? 2 : 3}
          placeholder={placeholder ?? (turns.length ? "Ask a follow-up… (it remembers this conversation)" : "Ask a research question…")}
          onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(); } }} />
        <div className="row">
          {!scoped ? (
            <label className="row small subtle" style={{ gap: 6, cursor: "pointer" }}>
              <input type="checkbox" checked={acquire} onChange={(e) => setAcquire(e.target.checked)} style={{ width: "auto" }} />
              Fetch new open-access papers when evidence is weak
            </label>
          ) : <span className="small subtle">Answers use only the {scope!.length} selected papers.</span>}
          <span className="spacer" />
          <span className="small faint">Enter to send · Shift+Enter for a new line</span>
          {busy ? <button type="button" onClick={() => abort.current?.abort()}>Stop</button> : null}
          <button className="primary" type="submit" disabled={busy || !q.trim()}>{busy ? <Spinner /> : null} Ask</button>
        </div>
      </form>
      <div ref={bottom} />
    </div>
  );
}
