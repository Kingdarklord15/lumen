import { useEffect, useState, type FormEvent } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { ErrorBox, Spinner, TYPE_LABEL } from "../components/common";
import { AuthorCandidateCard } from "../components/modules";
import { useWorkspace } from "../context/WorkspaceContext";
import { api } from "../services/api";
import type { AuthorCandidate, RefreshSchedule, WorkspaceType } from "../types";

const list = (s: string) => s.split(/[,;\n]/).map((x) => x.trim()).filter(Boolean);

const TYPES: { id: WorkspaceType; blurb: string }[] = [
  { id: "researcher", blurb: "Everything one person has published, disambiguated from namesakes." },
  { id: "topic", blurb: "The literature on a subject, kept current." },
  { id: "lab", blurb: "Several researcher workspaces merged into one searchable brain." },
  { id: "library", blurb: "Papers you add yourself: DOIs, links and PDFs." },
];

function Advanced({ v, set }: { v: Record<string, string>; set: (k: string, val: string) => void }) {
  const f = (k: string, label: string, ph: string) => (
    <label className="field">{label}<input value={v[k] ?? ""} onChange={(e) => set(k, e.target.value)} placeholder={ph} /></label>
  );
  return (
    <div className="grid grid-2">
      {f("affiliations", "Affiliations (comma separated)", "e.g. University of Oxford")}
      {f("collaborators", "Known collaborators", "e.g. Jane Smith, Ravi Patel")}
      {f("topics", "Domain topics", "e.g. CRISPR, gene editing")}
      {f("negative", "Exclude papers mentioning", "e.g. astronomy, economics")}
      {f("domain_prompt", "Domain wording for the AI (optional)", "e.g. molecular biology, genome engineering")}
      <label className="field">Auto-refresh
        <select value={v.refresh ?? "off"} onChange={(e) => set("refresh", e.target.value)}>
          <option value="off">Off</option><option value="weekly">Weekly</option><option value="monthly">Monthly</option>
        </select>
      </label>
    </div>
  );
}

export default function WorkspaceWizard() {
  const [params] = useSearchParams();
  const nav = useNavigate();
  const { workspaces, refresh } = useWorkspace();
  const [type, setType] = useState<WorkspaceType>((params.get("type") as WorkspaceType) || "researcher");
  const [q, setQ] = useState(params.get("q") ?? "");
  const [name, setName] = useState("");
  const [cands, setCands] = useState<AuthorCandidate[] | null>(null);
  const [picked, setPicked] = useState<Set<string>>(new Set());
  const [adv, setAdv] = useState<Record<string, string>>({});
  const [members, setMembers] = useState<Set<string>>(new Set());
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const setA = (k: string, val: string) => setAdv((a) => ({ ...a, [k]: val }));

  const findAuthors = async (e?: FormEvent) => {
    e?.preventDefault();
    if (!q.trim()) return;
    setBusy(true);
    setError(null);
    try {
      const c = await api.authors.search(q.trim());
      setCands(c);
      setPicked(new Set(c.length ? [c[0].openalex_id] : []));
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  };

  useEffect(() => {
    if (type === "researcher" && q && !cands) findAuthors();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const build = async () => {
    setBusy(true);
    setError(null);
    try {
      const common = {
        domain_prompt: adv.domain_prompt ?? "",
        refresh_schedule: (adv.refresh ?? "off") as RefreshSchedule,
      };
      let ws;
      if (type === "researcher") {
        const chosen = (cands ?? []).filter((c) => picked.has(c.openalex_id));
        if (!chosen.length) throw new Error("Tick at least one candidate");
        const years = chosen.flatMap((c) => c.years_active ?? []);
        const variants = Array.from(new Set([q.trim(), ...chosen.flatMap((c) => [c.name, ...c.alternatives.slice(0, 5)])]));
        ws = await api.workspaces.create({
          name: name || chosen[0].name, type, ...common,
          description: chosen[0].institutions.join(", "),
          seed: { query: q.trim() },
          rules: {
            name_variants: variants,
            author_ids: chosen.map((c) => c.openalex_id),
            institution_ids: chosen.flatMap((c) => c.institution_ids),
            affiliations: [...chosen.flatMap((c) => c.institutions), ...list(adv.affiliations ?? "")],
            collaborators: list(adv.collaborators ?? ""),
            domain_topics: [...list(adv.topics ?? ""), ...chosen.flatMap((c) => c.top_topics.slice(0, 3))],
            negative_terms: list(adv.negative ?? ""),
            active_years: years.length ? [Math.min(...years), Math.max(...years)] : null,
          },
        });
      } else if (type === "topic") {
        if (!q.trim()) throw new Error("Describe the topic");
        ws = await api.workspaces.create({
          name: name || q.trim(), type, ...common,
          seed: { query: q.trim(), topics: list(adv.topics ?? ""), from_year: adv.from_year ? Number(adv.from_year) : undefined },
          rules: { domain_topics: list(adv.topics ?? ""), negative_terms: list(adv.negative ?? "") },
        });
      } else if (type === "lab") {
        if (!members.size) throw new Error("Pick at least one researcher workspace");
        ws = await api.workspaces.create({ name: name || "My lab", type, ...common, member_workspace_ids: [...members] });
      } else {
        ws = await api.workspaces.create({ name: name || "My library", type: "library", ...common, build: false });
        const v = q.trim();
        if (v) {
          if (/^10\.\d{4,}\//.test(v) || v.includes("doi.org/")) await api.library.addDoi(ws.id, v);
          else if (/^https?:\/\//.test(v)) await api.library.addUrl(ws.id, v);
        }
      }
      refresh();
      nav(`/w/${ws.id}${ws.job ? `?job=${ws.job.id}` : ""}`);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div style={{ maxWidth: 860 }}>
      <h1>New workspace</h1>
      <p className="subtle">Choose what the workspace is about. Lumen discovers the papers, verifies they belong and fetches open-access full text.</p>
      <div className="grid grid-4" style={{ marginBottom: 20 }}>
        {TYPES.map((t) => (
          <div key={t.id} className={`card hover ${type === t.id ? "selected" : ""}`} style={{ cursor: "pointer" }} onClick={() => setType(t.id)}>
            <strong>{TYPE_LABEL[t.id]}</strong>
            <div className="small subtle" style={{ marginTop: 4 }}>{t.blurb}</div>
          </div>
        ))}
      </div>

      <div className="card stack">
        {type === "researcher" && (
          <>
            <div className="wizard-steps"><span className={!cands ? "on" : ""}>1 · Name</span><span className={cands ? "on" : ""}>2 · Pick the right person</span><span>3 · Build</span></div>
            <form className="row" onSubmit={findAuthors}>
              <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Researcher's name" style={{ flex: 1 }} />
              <button type="submit" disabled={busy}>{busy && !cands ? <Spinner /> : null} Find candidates</button>
            </form>
            {cands && cands.length === 0 ? <div className="notice">No OpenAlex authors match that name. Try another spelling.</div> : null}
            {cands && cands.length > 0 ? (
              <>
                <span className="small subtle">Tick every profile that is this person (OpenAlex sometimes splits one researcher into several).</span>
                <div className="grid grid-2">
                  {cands.map((c) => (
                    <AuthorCandidateCard key={c.openalex_id} c={c} selected={picked.has(c.openalex_id)}
                      onToggle={() => setPicked((s) => { const n = new Set(s); n.has(c.openalex_id) ? n.delete(c.openalex_id) : n.add(c.openalex_id); return n; })} />
                  ))}
                </div>
              </>
            ) : null}
          </>
        )}

        {type === "topic" && (
          <div className="grid grid-2">
            <label className="field" style={{ gridColumn: "1 / -1" }}>Topic or search query<input value={q} onChange={(e) => setQ(e.target.value)} placeholder="e.g. solid-state electrolytes for lithium batteries" /></label>
            <label className="field">Only papers from year<input type="number" value={adv.from_year ?? ""} onChange={(e) => setA("from_year", e.target.value)} placeholder="e.g. 2018" /></label>
          </div>
        )}

        {type === "lab" && (
          <div className="stack">
            <span className="small subtle">Members are researcher workspaces; each is disambiguated on its own, then merged here.</span>
            {workspaces.filter((w) => w.type === "researcher").length === 0 ? <div className="notice">Create a researcher workspace for each member first.</div> : null}
            {workspaces.filter((w) => w.type === "researcher").map((w) => (
              <label key={w.id} className="row" style={{ cursor: "pointer" }}>
                <input type="checkbox" style={{ width: "auto" }} checked={members.has(w.id)}
                  onChange={() => setMembers((s) => { const n = new Set(s); n.has(w.id) ? n.delete(w.id) : n.add(w.id); return n; })} />
                {w.name} <span className="faint small">{w.paper_count ?? 0} papers</span>
              </label>
            ))}
          </div>
        )}

        {type === "library" && (
          <label className="field">First paper (optional): a DOI or a URL<input value={q} onChange={(e) => setQ(e.target.value)} placeholder="10.1038/... or https://arxiv.org/abs/..." /></label>
        )}

        <label className="field">Workspace name (optional)<input value={name} onChange={(e) => setName(e.target.value)} placeholder="Defaults to the person or topic" /></label>
        {type !== "library" ? <details><summary className="small subtle" style={{ cursor: "pointer" }}>Refine membership rules</summary><div style={{ marginTop: 12 }}><Advanced v={adv} set={setA} /></div></details> : null}
        <ErrorBox error={error} />
        <div className="row">
          <span className="spacer" />
          <button className="primary" onClick={build} disabled={busy || (type === "researcher" && !picked.size)}>
            {busy && (type !== "researcher" || cands) ? <Spinner /> : null} Build workspace
          </button>
        </div>
      </div>
    </div>
  );
}
