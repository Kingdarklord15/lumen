# Lumen

Lumen turns any slice of the scientific literature into a grounded, citable workspace in minutes.
Point it at a researcher, a topic, a lab or a paper. It finds the literature (OpenAlex, Crossref,
Semantic Scholar), verifies what belongs, fetches legal open-access full text, and answers questions
with page-level citations.

Lumen is a standalone project. Nothing about a particular researcher or field is hardcoded:
everything domain-specific lives in user-created **Workspaces**.

## What's built (Phases 1–3)

| Phase | Delivered |
| --- | --- |
| 1 · Generic core | Workspaces (researcher, topic, lab, library), shared publication store, author verifier driven by per-workspace rules (weights 0.35 / 0.30 / 0.15 / 0.08 + active years, cutoff 0.40), harvesters, page-preserving PDF ingestion, figure extraction, per-workspace dense + BM25 indexes with RRF fusion, grounded agent, faithfulness evaluator |
| 2 · Acquire loop + jobs | Open-access resolver (OpenAlex → Semantic Scholar → Unpaywall → arXiv), safe downloader (50 MB cap, content-type and `%PDF` checks, no paywall bypass), in-process job queue, scheduled refresh, agent acquire round with a visible trace and NEW badges |
| 3 · Hero modules | **ScholarLens** (author wizard with OpenAlex candidate cards, profile: timeline, top papers, co-authors, topics), **Figure Search** (text + reverse-image search, CLIP when installed), **Claim Check** (decompose → retrieve/acquire → stance → Supported / Contradicted / Mixed / No evidence with quoted evidence), Home launchpad |

Coming next (Phases 4–5): Lit Review Copilot with Gap Finder, Paper Explainer with Prerequisite Trail,
Lab Twin expertise finder, Patent Bridge.

## Run it (Windows, macOS or Linux)

**Windows shortcut:** double-click `run_lumen.bat`. It sets everything up on the first run, starts the backend and frontend, and opens http://localhost:5173.

Requirements: Python 3.10+ and Node.js 18+.

### 1. Backend

```bash
cd backend
python -m venv .venv
# Windows:   .venv\Scripts\activate
# macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
copy .env.example .env        # macOS/Linux: cp .env.example .env
# edit .env: set LUMEN_CONTACT_EMAIL, and an LLM provider + key if you want written answers
uvicorn app.main:app --reload --port 8000
```

API docs: http://localhost:8000/docs

Optional, for better search and true image search (large download, includes PyTorch):

```bash
pip install -r requirements-ml.txt
```

Without it Lumen uses a hashing embedder for text and a visual fingerprint for figures, so it still
runs on any laptop. Indexes rebuild automatically when the embedder changes.

### 2. Frontend

```bash
cd frontend
npm install
npm run dev
```

Open http://localhost:5173.

### 3. Tests

```bash
cd backend
pytest
```

The suite runs fully offline (a fake web stands in for the APIs) and uses two fixture researchers
from unrelated fields (materials science and marine biology) to prove the core is general.

## Without an LLM

With `LUMEN_LLM_PROVIDER=none`, Ask returns the most relevant cited sentences instead of a written
answer, and Claim Check uses a transparent lexical stance heuristic. Set `anthropic` or `openai`
(any OpenAI-compatible endpoint, including local servers) for written answers, LLM claim
decomposition and NLI-style stance.

## Layout

```
backend/app/
├── config.py            app settings only (keys, paths, models)
├── db.py                SQLite schema: workspaces, publications, workspace_publications, chunks,
│                        figures, jobs, claims, reviews, members, patents
├── harvesters/          openalex.py, crossref.py, semantic_scholar.py
├── workspaces/          service.py, rules.py, harvest.py, seed_loader.py, profile.py
├── verification/        author_verifier.py
├── acquisition/         oa_resolver.py, downloader.py, fetch.py
├── ingest/              pdf_parser.py, chunker.py, figures.py, pipeline.py
├── search/              embedder.py, bm25.py, index.py, hybrid.py
├── agent/               research_agent.py (acquire loop), tools.py, evaluator.py
├── jobs/                queue.py, handlers.py, scheduler.py
├── figures/             clip_embedder.py, figure_index.py
├── claims/              decomposer.py, stance.py, verdict.py
└── api/                 workspaces.py, profile.py, misc.py
backend/seeds/           optional JSON seeds (load from the Workspaces page)
data/                    lumen.db, papers/, figures/, workspaces/<id>/{vector_index.npz,bm25.pkl}, global/
frontend/src/            pages/, components/, context/WorkspaceContext.tsx, hooks/useJob.ts, services/api.ts
```

## Safety and etiquette

- Ingested text is quoted evidence in prompts and can never change tools or instructions.
- A `mailto` goes in the User-Agent for OpenAlex's polite pool; Unpaywall gets your email.
- Per-host rate limits and retries; paywalls and bot checks are never bypassed (an HTML landing page
  is recorded as `download_failed`, a missing OA copy as `no_oa_copy`).
- PDFs are capped at 50 MB and checked before parsing.
