import { useEffect, useState } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { Bars, ErrorBox, JobProgress, Spinner, Stat, TYPE_LABEL } from "../components/common";
import { useWorkspace } from "../context/WorkspaceContext";
import { useAsync } from "../hooks/useAsync";
import { useJob } from "../hooks/useJob";
import { api } from "../services/api";

const STATES: [string, string][] = [
  ["ingested", "Full text ingested"], ["not_attempted", "Abstract only"], ["no_oa_copy", "No open-access copy"],
  ["download_failed", "Download failed"], ["parse_failed", "Parse failed"],
];

export default function Overview() {
  const { id = "" } = useParams();
  const [params, setParams] = useSearchParams();
  const { refresh } = useWorkspace();
  const ws = useAsync(() => api.workspaces.get(id), [id]);
  const jobs = useAsync(() => api.jobs.list(id), [id]);
  const [jobId, setJobId] = useState<string | null>(params.get("job"));
  const [prompt, setPrompt] = useState("");

  useEffect(() => {
    if (!jobId && jobs.data) {
      const live = jobs.data.find((j) => j.status === "running" || j.status === "queued");
      if (live) setJobId(live.id);
    }
  }, [jobs.data, jobId]);

  useEffect(() => setPrompt(ws.data?.domain_prompt ?? ""), [ws.data?.domain_prompt]);

  const job = useJob(jobId, () => {
    ws.reload();
    jobs.reload();
    refresh();
    setTimeout(() => {
      setJobId(null);
      if (params.get("job")) setParams({});
    }, 1500);
  });

  if (ws.loading && !ws.data) return <Spinner />;
  if (ws.error || !ws.data) return <ErrorBox error={ws.error ?? "Workspace not found"} />;
  const w = ws.data;
  const s = w.stats!;

  const run = async (fn: () => Promise<{ id: string }>) => setJobId((await fn()).id);

  return (
    <div className="stack" style={{ gap: 20 }}>
      <div className="page-head">
        <div>
          <div className="row"><h1>{w.name}</h1><span className="chip">{TYPE_LABEL[w.type]}</span></div>
          <span className="subtle">{w.description || "No description"}</span>
        </div>
        <div className="row">
          {w.type !== "library" ? <button onClick={() => run(() => api.workspaces.harvest(id))} disabled={!!job && job.status !== "done" && job.status !== "failed"}>Re-discover papers</button> : null}
          <button onClick={() => run(() => api.workspaces.fetchOA(id))}>Fetch open-access full text</button>
          <Link className="btn primary" to={`/w/${id}/ask`}>Ask this workspace</Link>
        </div>
      </div>

      <JobProgress job={job} />

      <div className="grid grid-4">
        <Stat label="Papers" value={s.papers.toLocaleString()} />
        <Stat label="Full texts ingested" value={s.fulltext.toLocaleString()} />
        <Stat label="Citations" value={s.citations.toLocaleString()} />
        <Stat label="Figures extracted" value={s.figures.toLocaleString()} />
      </div>

      <div className="grid grid-2">
        <div className="card">
          <h3>Papers per year</h3>
          {s.by_year.length ? <Bars data={s.by_year.map((y) => ({ label: String(y.year), value: y.n }))} /> : <span className="faint small">No dated papers yet.</span>}
        </div>
        <div className="card">
          <h3>Full-text status</h3>
          <div className="stack" style={{ gap: 8 }}>
            {STATES.map(([k, label]) => {
              const n = s.fulltext_states[k as keyof typeof s.fulltext_states] ?? 0;
              return (
                <div key={k} className="stack" style={{ gap: 3 }}>
                  <div className="row small"><span>{label}</span><span className="spacer" /><span className="subtle">{n}</span></div>
                  <div className="progress"><div style={{ width: `${s.papers ? (n / s.papers) * 100 : 0}%` }} /></div>
                </div>
              );
            })}
          </div>
          <p className="small faint">Only legal open-access copies are fetched. Paywalled papers stay searchable by abstract.</p>
        </div>
      </div>

      <div className="card stack">
        <h3>How this workspace decides membership</h3>
        {w.type === "researcher" ? (
          <div className="small subtle stack" style={{ gap: 4 }}>
            <span>Name variants: {w.rules.name_variants.join(", ") || "—"}</span>
            <span>Pinned OpenAlex IDs: {w.rules.author_ids.join(", ") || "—"}</span>
            <span>Affiliations: {w.rules.affiliations.slice(0, 6).join(", ") || "—"}</span>
            <span>Score cutoff: {w.rules.score_cutoff}</span>
          </div>
        ) : w.type === "topic" ? (
          <div className="small subtle">Query “{String(w.seed.query ?? w.name)}” · minimum similarity {w.rules.min_similarity}{w.rules.negative_terms.length ? ` · excludes ${w.rules.negative_terms.join(", ")}` : ""}</div>
        ) : (
          <div className="small subtle">{w.type === "lab" ? "Merged from member researcher workspaces." : "Whatever you add, plus papers the agent finds while answering."}</div>
        )}
        <label className="field">Domain wording for the AI
          <div className="row">
            <input value={prompt} onChange={(e) => setPrompt(e.target.value)} placeholder="e.g. materials science, TEM" style={{ flex: 1 }} />
            <button disabled={prompt === (w.domain_prompt ?? "")} onClick={async () => { await api.workspaces.update(id, { domain_prompt: prompt }); ws.reload(); }}>Save</button>
          </div>
        </label>
      </div>
    </div>
  );
}
