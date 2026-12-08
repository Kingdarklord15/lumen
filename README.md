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

| 4 · RAG upgrade | BGE embeddings + cross-encoder reranking (fastembed, ONNX, no PyTorch), query rewriting, multi-query + HyDE expansion, chat with conversation memory, streamed answers, papers-scoped chat, self-healing index, local LLM via **Ollama** |
| 5 · Insight modules | **Trend Radar** (rising / emerging / fading subtopics, hot papers, briefing), **Lit Review + Gap Finder** (themed, cited, versioned review; stated gaps, rarely-combined topics, open questions), **Paper Explainer** (beginner / student / expert, glossary, prerequisite reading trail), **Compare & Chat** (2–6 papers side by side, then chat with only those papers) |

Coming next: Lab Twin expertise finder, Patent Bridge.

## How a question is answered (RAG)

1. **Plan**: the LLM rewrites a follow-up into a standalone question using the conversation, writes 2–3
   alternative searches and a short hypothetical answer (HyDE). Without an LLM, follow-ups are resolved heuristically.
2. **Retrieve**: every query runs dense (BGE-small) and BM25 search; the rankings are fused with Reciprocal Rank Fusion.
3. **Rerank**: a cross-encoder (ms-marco MiniLM) reads the question with each of the top 30 passages; a diversity
   pass keeps one paper from filling every slot.
4. **Acquire** (optional): if evidence is weak, Lumen finds and reads new open-access papers, then searches again.
5. **Answer**: streamed from the evidence only, with `[E1]` citations to page-level passages.
6. **Check**: a faithfulness score flags sentences the cited passages don't support.

Chats are saved per workspace; scoped chats (Compare) only ever see the selected papers.

## Run it (Windows, macOS or Linux)


Requirements: Python 3.10+ and Node.js 18+. For written answers, install [Ollama](https://ollama.com) and run
`ollama pull llama3.1:8b` (or use an Anthropic / OpenAI-compatible key).

**Windows shortcut:** double-click `run_lumen.bat`. It installs everything on the first run (and again after an
update), starts Ollama if it isn't running, starts the backend (port 8765) and frontend, and opens http://localhost:5173.

The first search downloads the embedding and reranking models (about 130 MB, once).

### 1. Backend

```bash
cd backend
python -m venv .venv
# Windows:   .venv\Scripts\activate
# macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
copy .env.example .env        # macOS/Linux: cp .env.example .env
# edit .env: set LUMEN_CONTACT_EMAIL, and an LLM provider + key if you want written answers
uvicorn app.main:app --reload --port 8765
```

API docs: http://localhost:8765/docs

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

The suite (52 tests) runs fully offline (a fake web stands in for the APIs) and uses two fixture researchers
from unrelated fields (materials science and marine biology) to prove the core is general.

## Without an LLM

With `LUMEN_LLM_PROVIDER=none` (or Ollama stopped), Ask returns the most relevant cited sentences instead of a
written answer, reviews and explanations are extractive, and Claim Check uses a transparent lexical stance
heuristic. Set `ollama` (local, free), `anthropic` or `openai` (any OpenAI-compatible endpoint) for written
answers, query rewriting, LLM-written reviews and explanations, and NLI-style stance.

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
├── search/              embedder.py, bm25.py, index.py, hybrid.py, rerank.py
├── agent/               research_agent.py (acquire loop), tools.py, evaluator.py
├── jobs/                queue.py (network + analysis worker lanes), handlers.py, scheduler.py
├── rag/                 query.py (rewrite, multi-query, HyDE), memory.py (conversations)
├── insights/            trends.py, review.py, explainer.py, compare.py, text.py
├── figures/             clip_embedder.py, figure_index.py
├── claims/              decomposer.py, stance.py, verdict.py
└── api/                 workspaces.py, profile.py, misc.py, insights.py
backend/seeds/           optional JSON seeds (load from the Workspaces page)
data/                    lumen.db, papers/, figures/, workspaces/<id>/{vector_index.npz,bm25.pkl}, global/
frontend/src/            pages/ (Ask, Trends, Review, Explain, Compare, …), components/Chat.tsx, services/api.ts
```

## Safety and etiquette

- Ingested text is quoted evidence in prompts and can never change tools or instructions.
- A `mailto` goes in the User-Agent for OpenAlex's polite pool; Unpaywall gets your email.
- Per-host rate limits and retries; paywalls and bot checks are never bypassed (an HTML landing page
  is recorded as `download_failed`, a missing OA copy as `no_oa_copy`).
- PDFs are capped at 50 MB and checked before parsing.
