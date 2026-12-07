import { useEffect, useState, type FormEvent } from "react";
import { useSearchParams } from "react-router-dom";
import { Empty, ErrorBox, Spinner } from "../components/common";
import { FigureGrid, ImageDropSearch } from "../components/modules";
import { useWorkspace } from "../context/WorkspaceContext";
import { api } from "../services/api";
import type { FigureHit } from "../types";

/** Figure Search: Google Images for science — text or reverse-image search over every figure. */
export default function FigureSearch() {
  const [params] = useSearchParams();
  const { workspaces } = useWorkspace();
  const [q, setQ] = useState(params.get("q") ?? "");
  const [scope, setScope] = useState("");
  const [hits, setHits] = useState<FigureHit[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [preview, setPreview] = useState<string | null>(null);

  const run = async (fn: () => Promise<FigureHit[]>) => {
    setBusy(true);
    setError(null);
    try {
      setHits(await fn());
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const submit = (e?: FormEvent) => {
    e?.preventDefault();
    if (q.trim().length < 2) return;
    setPreview(null);
    run(() => api.figures.search(q.trim(), scope));
  };

  useEffect(() => {
    if (q) submit();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const byImage = (f: File) => {
    setPreview(URL.createObjectURL(f));
    run(() => api.figures.searchImage(f, scope));
  };

  return (
    <div className="stack" style={{ gap: 18 }}>
      <div><h1>Figure Search</h1><span className="subtle">Search every extracted figure by description, or upload an image to find similar ones. Each result links to its paper and page.</span></div>
      <form className="row" onSubmit={submit}>
        <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="e.g. HRTEM of a twin boundary, phase diagram, Western blot" style={{ flex: 1 }} />
        <select value={scope} onChange={(e) => setScope(e.target.value)} style={{ width: 220 }} aria-label="Scope">
          <option value="">All workspaces</option>
          {workspaces.map((w) => <option key={w.id} value={w.id}>{w.name}</option>)}
        </select>
        <button className="primary" type="submit" disabled={busy}>{busy ? <Spinner /> : null} Search</button>
      </form>
      <ImageDropSearch onFile={byImage} />
      {preview ? <div className="row small subtle"><img src={preview} alt="query" style={{ height: 60, borderRadius: 6, border: "1px solid var(--border)" }} /> Figures that look like this image</div> : null}
      <ErrorBox error={error} />
      {hits && hits.length === 0 ? <div className="card"><Empty title="No figures found">Figures are extracted when full text is ingested. Fetch open-access full text in a workspace first.</Empty></div> : null}
      {hits && hits.length > 0 ? <FigureGrid hits={hits} /> : null}
    </div>
  );
}
