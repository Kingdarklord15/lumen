import { useEffect, useState, type FormEvent } from "react";
import { useSearchParams } from "react-router-dom";
import { ErrorBox, Spinner } from "../components/common";
import { AgentTrace, ClaimVerdictCard } from "../components/modules";
import { useWorkspace } from "../context/WorkspaceContext";
import { useAsync } from "../hooks/useAsync";
import { api } from "../services/api";
import type { ClaimVerdict } from "../types";

/** Claim Check: verify a scientific claim against the literature. */
export default function ClaimCheck() {
  const [params] = useSearchParams();
  const { workspaces } = useWorkspace();
  const [text, setText] = useState(params.get("q") ?? "");
  const [scope, setScope] = useState("");
  const [result, setResult] = useState<ClaimVerdict | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const history = useAsync(() => api.claims.list(), []);

  const check = async (e?: FormEvent) => {
    e?.preventDefault();
    if (text.trim().length < 5) return;
    setBusy(true);
    setError(null);
    try {
      setResult(await api.claims.check(text.trim(), scope));
      history.reload();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  };

  useEffect(() => {
    if (text) check();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const open = async (id: string) => setResult(await api.claims.get(id));

  return (
    <div className="stack" style={{ gap: 18 }}>
      <div><h1>Claim Check</h1><span className="subtle">Paste a sentence. Lumen splits it into atomic claims, finds evidence (reading new open-access papers if needed) and labels each one with quoted, page-level evidence.</span></div>
      <form className="card stack" onSubmit={check}>
        <textarea value={text} onChange={(e) => setText(e.target.value)} rows={3} placeholder="e.g. Intermittent fasting improves insulin sensitivity in adults with obesity." />
        <div className="row">
          <select value={scope} onChange={(e) => setScope(e.target.value)} style={{ width: 260 }} aria-label="Evidence from">
            <option value="">Search the open literature</option>
            {workspaces.filter((w) => w.name !== "Claim Check library").map((w) => <option key={w.id} value={w.id}>Only workspace: {w.name}</option>)}
          </select>
          <span className="spacer" />
          <button className="primary" type="submit" disabled={busy}>{busy ? <Spinner /> : null} Check claim</button>
        </div>
        {busy ? <span className="small faint">Checking… this can take a minute when new papers are fetched.</span> : null}
      </form>
      <ErrorBox error={error} />
      {result ? (
        <div className="grid" style={{ gridTemplateColumns: "minmax(0, 2fr) minmax(0, 1fr)" }}>
          <ClaimVerdictCard v={result} />
          {result.trace?.length ? <div className="card"><h3>Trace</h3><AgentTrace steps={result.trace} /></div> : <div />}
        </div>
      ) : null}

      <h2>Checked claims</h2>
      <div className="card" style={{ padding: 0 }}>
        <table>
          <tbody>
            {(history.data ?? []).map((c) => (
              <tr key={c.id} style={{ cursor: "pointer" }} onClick={() => open(c.id)}>
                <td style={{ width: 130 }}><span className={`verdict ${c.verdict}`} style={{ fontSize: 12 }}>{c.verdict}</span></td>
                <td>{c.text}</td>
                <td className="small faint" style={{ whiteSpace: "nowrap" }}>{c.created_at ? new Date(c.created_at * 1000).toLocaleDateString() : ""}</td>
              </tr>
            ))}
            {history.data?.length === 0 ? <tr><td className="faint">No claims checked yet.</td></tr> : null}
          </tbody>
        </table>
      </div>
    </div>
  );
}
