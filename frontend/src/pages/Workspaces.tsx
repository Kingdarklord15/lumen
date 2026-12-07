import { Link, useNavigate } from "react-router-dom";
import { Empty, ErrorBox, Spinner, TYPE_LABEL } from "../components/common";
import { useWorkspace } from "../context/WorkspaceContext";
import { useAsync } from "../hooks/useAsync";
import { api } from "../services/api";

function ago(ts: number | null) {
  if (!ts) return "never";
  const d = (Date.now() / 1000 - ts) / 86400;
  return d < 1 ? "today" : `${Math.floor(d)} days ago`;
}

export default function Workspaces() {
  const { workspaces, refresh } = useWorkspace();
  const seeds = useAsync(() => api.workspaces.seeds(), []);
  const nav = useNavigate();

  const remove = async (id: string, name: string) => {
    if (!confirm(`Delete the workspace “${name}”? Papers stay available to your other workspaces.`)) return;
    await api.workspaces.remove(id);
    refresh();
  };

  const loadSeed = async (file: string) => {
    const ws = await api.workspaces.loadSeed(file);
    refresh();
    nav(`/w/${ws.id}${ws.job ? `?job=${ws.job.id}` : ""}`);
  };

  return (
    <div>
      <div className="page-head">
        <div>
          <h1>Workspaces</h1>
          <span className="subtle">Each workspace is an isolated collection of papers, plus the rules that decide what belongs in it.</span>
        </div>
        <Link to="/workspaces/new" className="btn primary">New workspace</Link>
      </div>

      {workspaces.length === 0 ? (
        <div className="card"><Empty title="No workspaces yet">Create one to start building a library.</Empty></div>
      ) : (
        <div className="card" style={{ padding: 0 }}>
          <table>
            <thead>
              <tr><th>Name</th><th>Type</th><th>Papers</th><th>Full text</th><th>Refresh</th><th>Last refreshed</th><th /></tr>
            </thead>
            <tbody>
              {workspaces.map((w) => (
                <tr key={w.id}>
                  <td><Link className="link" to={`/w/${w.id}`}>{w.name}</Link><div className="small faint">{w.description}</div></td>
                  <td><span className="chip">{TYPE_LABEL[w.type]}</span></td>
                  <td>{w.paper_count ?? 0}</td>
                  <td>{w.fulltext_count ?? 0}</td>
                  <td>
                    <select
                      value={w.refresh_schedule}
                      style={{ width: 110 }}
                      onChange={async (e) => { await api.workspaces.update(w.id, { refresh_schedule: e.target.value as "off" | "weekly" | "monthly" }); refresh(); }}
                    >
                      <option value="off">Off</option><option value="weekly">Weekly</option><option value="monthly">Monthly</option>
                    </select>
                  </td>
                  <td className="small subtle">{ago(w.last_refreshed_at)}</td>
                  <td><button className="ghost danger" onClick={() => remove(w.id, w.name)}>Delete</button></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      <h2 style={{ marginTop: 28 }}>Start from a seed</h2>
      <ErrorBox error={seeds.error} />
      {seeds.loading ? <Spinner /> : null}
      <div className="grid grid-3">
        {seeds.data?.map((s) => (
          <div key={s.file} className="card stack" style={{ gap: 6 }}>
            <div className="row"><strong>{s.name}</strong><span className="spacer" /><span className="chip">{TYPE_LABEL[s.type]}</span></div>
            <span className="small subtle">{s.description}</span>
            <div><button onClick={() => loadSeed(s.file)}>Load seed</button></div>
          </div>
        ))}
      </div>
      {seeds.data?.length === 0 ? <p className="small faint">Drop JSON seed files into backend/seeds/ to list them here.</p> : null}
    </div>
  );
}
