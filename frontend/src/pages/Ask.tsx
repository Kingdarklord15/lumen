import { useParams, useSearchParams } from "react-router-dom";
import { Chat } from "../components/Chat";
import { useWorkspace } from "../context/WorkspaceContext";
import { useAsync } from "../hooks/useAsync";
import { api } from "../services/api";
import { timeAgo } from "../utils/time";

export default function Ask() {
  const { id = "" } = useParams();
  const { active } = useWorkspace();
  const [params, setParams] = useSearchParams();
  const cid = params.get("c");
  const convs = useAsync(() => api.conversations.list(id), [id, cid]);

  const open = (c: string | null) => setParams(c ? { c } : {}, { replace: false });
  const remove = async (c: string) => {
    await api.conversations.remove(c);
    if (c === cid) open(null);
    convs.reload();
  };

  return (
    <div className="grid with-chat-list">
      <div className="stack sticky" style={{ gap: 6 }}>
        <button className="primary" onClick={() => open(null)}>+ New chat</button>
        <div className="small faint" style={{ paddingTop: 8 }}>Conversations</div>
        {(convs.data ?? []).length === 0 ? <span className="small faint">Your chats are saved here.</span> : null}
        <div className="chat-list">
        {(convs.data ?? []).map((c) => (
          <div key={c.id} className={`conv ${c.id === cid ? "on" : ""}`} title={c.title} role="button" tabIndex={0}
            onClick={() => open(c.id)} onKeyDown={(e) => { if (e.key === "Enter" && e.target === e.currentTarget) open(c.id); }}>
            <div className="conv-title">{c.title}</div>
            <div className="row small faint" style={{ gap: 6 }}>
              <span>{timeAgo(c.updated_at)}</span>
              {c.scope?.length ? <span className="chip">{c.scope.length} papers</span> : null}
              <span className="spacer" />
              <button className="ghost small" onClick={(e) => { e.stopPropagation(); remove(c.id); }} title="Delete chat" aria-label="Delete chat">✕</button>
            </div>
          </div>
        ))}
        </div>
      </div>
      <div className="stack" style={{ gap: 18 }}>
        <div>
          <h1>Ask {active?.name ?? "this workspace"}</h1>
          <span className="subtle">
            Answers come only from the workspace's papers, with page citations. Each question is rewritten and expanded,
            searched by meaning and keywords, reranked, then answered. Follow-ups remember the conversation.
          </span>
        </div>
        <Chat key={id} workspaceId={id} conversationId={cid} onConversation={(c) => { open(c); }} />
      </div>
    </div>
  );
}
