import { useParams, useSearchParams } from "react-router-dom";
import { Chat } from "../components/Chat";
import { useWorkspace } from "../context/WorkspaceContext";
import { useAsync } from "../hooks/useAsync";
import { api } from "../services/api";

function ago(ts: number): string {
  const s = Date.now() / 1000 - ts;
  if (s < 60) return "just now";
  if (s < 3600) return `${Math.floor(s / 60)} min ago`;
  if (s < 86400) return `${Math.floor(s / 3600)} h ago`;
  return new Date(ts * 1000).toLocaleDateString();
}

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
    <div className="grid" style={{ gridTemplateColumns: "220px minmax(0, 1fr)", alignItems: "start", gap: 20 }}>
      <div className="stack" style={{ gap: 6, position: "sticky", top: 20 }}>
        <button className="primary" onClick={() => open(null)}>+ New chat</button>
        <div className="nav-group" style={{ paddingLeft: 2 }}>Conversations</div>
        {(convs.data ?? []).length === 0 ? <span className="small faint">Your chats are saved here.</span> : null}
        {(convs.data ?? []).map((c) => (
          <div key={c.id} className={`conv ${c.id === cid ? "on" : ""}`} onClick={() => open(c.id)} title={c.title}>
            <div className="conv-title">{c.title}</div>
            <div className="row small faint" style={{ gap: 6 }}>
              <span>{ago(c.updated_at)}</span>
              {c.scope?.length ? <span className="chip">{c.scope.length} papers</span> : null}
              <span className="spacer" />
              <button className="ghost small" onClick={(e) => { e.stopPropagation(); remove(c.id); }} title="Delete chat">✕</button>
            </div>
          </div>
        ))}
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
