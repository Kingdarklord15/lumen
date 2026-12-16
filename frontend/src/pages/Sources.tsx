import { useState, type FormEvent } from "react";
import { useParams } from "react-router-dom";
import { ErrorBox, JOB_LABEL, JobProgress } from "../components/common";
import { useAsync } from "../hooks/useAsync";
import { useJob } from "../hooks/useJob";
import { api } from "../services/api";
import type { Job } from "../types";
import { dateTime } from "../utils/time";

/** A job's result in words, e.g. "attempted: 40 · ingested: 31 · no oa copy: 9", or why it failed. */
function outcome(job: Job): string {
  const { error, states, ...rest } = (job.result ?? {}) as Record<string, unknown>;
  if (error) return String(error);
  return Object.entries({ ...rest, ...(states as object | undefined) })
    .filter(([, value]) => typeof value === "number" || typeof value === "string")
    .filter(([name]) => !name.endsWith("_id"))
    .map(([name, value]) => `${name.replace(/_/g, " ")}: ${value}`)
    .join(" · ");
}

export default function Sources() {
  const { id = "" } = useParams();
  const jobs = useAsync(() => api.jobs.list(id), [id]);
  const [doi, setDoi] = useState("");
  const [url, setUrl] = useState("");
  const [msg, setMsg] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [liveJob, setLiveJob] = useState<string | null>(null);
  const job = useJob(liveJob, () => jobs.reload());

  const wrap = async (fn: () => Promise<string | null | undefined>) => {
    setError(null);
    setMsg(null);
    try {
      const jid = await fn();
      if (jid) setLiveJob(jid);
      jobs.reload();
    } catch (e) {
      setError((e as Error).message);
    }
  };

  const addDoi = (e: FormEvent) => {
    e.preventDefault();
    wrap(async () => {
      const r = await api.library.addDoi(id, doi.trim());
      setDoi("");
      setMsg("Paper added; fetching its open-access full text.");
      return r.job.id;
    });
  };
  const addUrl = (e: FormEvent) => {
    e.preventDefault();
    wrap(async () => {
      await api.library.addUrl(id, url.trim());
      setUrl("");
      setMsg("Page ingested.");
      return null;
    });
  };
  const upload = (f: File) =>
    wrap(async () => {
      const r = await api.library.upload(id, f);
      setMsg(`Uploaded ${f.name}.`);
      return r.job.id;
    });

  return (
    <div className="stack" style={{ gap: 18 }}>
      <div><h1>Sources & Jobs</h1><span className="subtle">Add papers by DOI, link or PDF, and watch background work.</span></div>

      <div className="grid grid-3">
        <form className="card stack" onSubmit={addDoi}>
          <h3>Add by DOI</h3>
          <input value={doi} onChange={(e) => setDoi(e.target.value)} placeholder="10.1038/nature12373" />
          <div><button type="submit" disabled={!doi.trim()}>Add paper</button></div>
        </form>
        <form className="card stack" onSubmit={addUrl}>
          <h3>Add a PDF or web link</h3>
          <input value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://arxiv.org/pdf/…" />
          <div><button type="submit" disabled={!/^https?:\/\//.test(url.trim())}>Ingest link</button></div>
        </form>
        <div className="card stack">
          <h3>Upload a PDF</h3>
          <input type="file" accept="application/pdf" onChange={(e) => e.target.files?.[0] && upload(e.target.files[0])} />
          <span className="small faint">Up to 50 MB.</span>
        </div>
      </div>
      <div className="row">
        <button onClick={() => wrap(async () => (await api.workspaces.fetchOA(id, 200)).id)}>Fetch all open-access full text</button>
        <span className="small faint">Resolves each paper through OpenAlex, Semantic Scholar, Unpaywall and arXiv. Paywalls are never bypassed.</span>
      </div>
      {msg ? <div className="card flat small">{msg}</div> : null}
      <ErrorBox error={error} />
      <JobProgress job={job} />

      <h2>Job history</h2>
      <div className="card table-card">
        <table>
          <thead><tr><th>Job</th><th>Status</th><th>Progress</th><th>Started</th><th>Finished</th><th>Result</th></tr></thead>
          <tbody>
            {(jobs.data ?? []).map((j) => (
              <tr key={j.id}>
                <td>{JOB_LABEL[j.kind] ?? j.kind}</td>
                <td><span className={`chip ${j.status === "done" ? "good" : j.status === "failed" ? "bad" : "accent"}`}>{j.status}</span></td>
                <td>{Math.round(j.progress * 100)}%</td>
                <td className="small subtle">{dateTime(j.started_at)}</td>
                <td className="small subtle">{dateTime(j.finished_at)}</td>
                <td className="small subtle">{outcome(j)}</td>
              </tr>
            ))}
            {jobs.data?.length === 0 ? <tr><td colSpan={6} className="faint">No jobs yet.</td></tr> : null}
          </tbody>
        </table>
      </div>
    </div>
  );
}
