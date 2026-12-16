<div align="center">

# 🔦 Lumen

**Point it at any slice of the scientific literature. Get a grounded, citable research workspace in minutes.**

Lumen finds the papers, verifies what belongs, reads the legal open-access full text, and answers your
questions with page-level citations. It also shows where a field is heading, writes the literature review,
and finds the gaps.

![Python](https://img.shields.io/badge/Python-3.10+-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-backend-009688?logo=fastapi&logoColor=white)
![React](https://img.shields.io/badge/React_18-TypeScript-61DAFB?logo=react&logoColor=black)
![Ollama](https://img.shields.io/badge/LLM-Ollama_(local)-000000?logo=ollama&logoColor=white)
![Tests](https://img.shields.io/badge/tests-72_passing-2ea44f)
![Local-first](https://img.shields.io/badge/local--first-no_cloud_needed-6f42c1)

![Lumen home](docs/screenshots/home.png)

</div>

---

## Contents

- [Why Lumen](#why-lumen)
- [Features](#features)
- [Quick start](#quick-start)
- [How a question is answered (RAG)](#how-a-question-is-answered-rag)
- [Feature tour](#feature-tour)
- [Configuration](#configuration)
- [Tech stack](#tech-stack)
- [API reference](#api-reference)
- [Project layout](#project-layout)
- [New to this code? Start here](#new-to-this-code-start-here)
- [Testing](#testing)
- [Troubleshooting](#troubleshooting)
- [Safety and etiquette](#safety-and-etiquette)
- [Roadmap](#roadmap)

## Why Lumen

General chatbots answer from memory and can invent citations. Lumen answers **only from papers it has
actually read**, shows you the exact passage and page behind every sentence, and tells you when the
evidence isn't there. If the evidence is weak, it goes and finds more open-access papers, reads them,
and tries again.

Nothing is hardcoded to one field. Everything domain-specific lives in a **workspace** you create:
a researcher, a topic, a lab, or your own library of PDFs.

## Features

| | Feature | What it does |
|---|---|---|
| 💬 | **Ask (chat)** | Cited answers that stream in as they're written. Follow-ups remember the conversation, and chats are saved per workspace. |
| 📈 | **Trend Radar** | Rising, emerging and fading subtopics measured by share of papers over time, plus the fastest-cited recent papers and a short briefing. |
| 📚 | **Lit Review & Gaps** | Groups papers into themes and writes a cited section for each. Lists what authors say is still open and which common topics are rarely studied together, then turns these into research questions. Versioned, downloadable as Markdown. |
| 🎓 | **Paper Explainer** | Any paper at beginner, student or expert level, with a glossary and a "read these first" trail of the foundational works it builds on. |
| ⚖️ | **Compare & Chat** | 2–6 papers side by side on problem, approach, data, results and limitations, each cell linked to its page. Then chat with only those papers. |
| 🔬 | **ScholarLens** | Researcher profiles: author verification, timeline, top papers, co-authors and topics. |
| 🖼️ | **Figure Search** | Find figures by text or by uploading an image. |
| ✅ | **Claim Check** | Splits a claim into parts and labels each Supported, Contradicted, Mixed or No evidence, with quotes. |
| 📥 | **Acquire loop** | Finds legal open-access PDFs (OpenAlex → Semantic Scholar → Unpaywall → arXiv), downloads them safely and reads them page by page. |

Everything works **without an AI model**: answers, reviews and explanations then quote the papers
directly instead of being written. Add **Ollama** (free, local) for written answers.

## Quick start

**You need:** [Python 3.10+](https://www.python.org/downloads/) and [Node.js 18+](https://nodejs.org/).
For written answers, also install [Ollama](https://ollama.com) and pull a model:

```bash
ollama pull llama3.1:8b
```

### Windows: one click

Double-click **`run_lumen.bat`**. It:

1. creates the Python environment and installs packages (first run, and again after an update)
2. creates `backend/.env` from `.env.example`
3. starts Ollama if it's installed but not running
4. starts the backend (port **8765**) and the frontend (port **5173**) in two windows
5. opens http://localhost:5173

Close the two windows to stop Lumen. The first question downloads the embedding and reranking models
(about 130 MB, once).

### Any OS: manual

```bash
# 1. Backend
cd backend
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env               # Windows: copy .env.example .env
uvicorn app.main:app --reload --port 8765
```

```bash
# 2. Frontend (new terminal)
cd frontend
npm install
npm run dev
```

Open **http://localhost:5173**. Interactive API docs are at http://localhost:8765/docs.

### Your first workspace

1. On the home page choose **Topic** (or Researcher, Paper, Claim…) and type, e.g. *LLM agents tool use*.
2. Lumen harvests matching papers, checks they belong, and starts downloading open-access full text in the background.
3. Open **Ask (chat)** and ask a question, or try **Trend Radar**, **Lit Review & Gaps** and **Compare & Chat**
   in the sidebar.

## How a question is answered (RAG)

```mermaid
flowchart LR
    Q([Question + chat history]) --> P[Plan<br/>standalone rewrite<br/>multi-query + HyDE]
    P --> R[Retrieve<br/>BGE dense + BM25<br/>per query]
    R --> F[Fuse<br/>Reciprocal Rank Fusion]
    F --> X[Rerank<br/>cross-encoder<br/>+ per-paper diversity]
    X --> W{Evidence<br/>strong?}
    W -- no --> A[Acquire<br/>find + read new<br/>open-access papers]
    A --> R
    W -- yes --> G[Generate<br/>streamed, cited E1, E2…]
    G --> C[Check<br/>faithfulness score]
    C --> O([Answer + sources + trace])
```

1. **Plan.** The model rewrites a follow-up ("and its limitations?") into a full question using the
   conversation. It also writes 2–3 alternative searches and a short hypothetical answer (HyDE), which
   often lands closer to the right passages than the question does. Without a model, follow-ups are
   resolved with a simple rule.
2. **Retrieve.** Every query runs a meaning-based search (BGE-small embeddings) and a keyword search
   (BM25). All the rankings are merged with Reciprocal Rank Fusion.
3. **Rerank.** A cross-encoder reads the question together with each of the top 30 passages, which is
   far more precise than embeddings alone. A diversity pass stops one paper from filling every slot.
4. **Acquire.** If the best evidence is weak, Lumen discovers new open-access papers, reads them and
   searches again (once per question, and never in a scoped chat).
5. **Generate.** The answer is written only from the evidence and streamed to you, with `[E1]`-style
   citations to page-level passages.
6. **Check.** A faithfulness score shows how much of the answer the cited passages actually support,
   and lists any unsupported sentences.

Every answer includes a **"How this was answered"** panel showing the rewritten question, the extra
searches, the models used and each step's timing.

## Feature tour

### Ask (chat)

<img src="docs/screenshots/chat.png" alt="Chat with cited, streamed answers" width="720">

Click any citation number to jump to its passage. Each source shows the paper, the page and the
reranker's relevance score. Tick **Fetch new open-access papers** to let Lumen grow the workspace
when the evidence is thin.

### Trend Radar

![Trend Radar](docs/screenshots/trend-radar.png)

Compares the last two publication years with the three before. Each subtopic gets a sparkline, its
before → after paper counts and its growth. Subtopics come from OpenAlex topics plus phrases mined from
titles and abstracts. Shares are used instead of raw counts, so a field that's simply growing doesn't
make everything look like it's rising. Click **Compare** on any trend to put its leading papers side by side.

### Lit Review & Gaps

![Literature review](docs/screenshots/review.png)

Papers are clustered into themes (k-means on their embeddings), each theme is named and written up
with numbered references, and the gap finder combines three signals:

- **Stated gaps**: sentences where authors say something remains unclear, limited or left for future work
- **Missing combinations**: common topics that appear together far less often than you'd expect
- **Thin or fading themes**: areas with few or no recent papers

Each run is saved as a new version with a diff against the previous one.

### Paper Explainer

![Paper Explainer](docs/screenshots/explain.png)

Open any paper and click **Explain this paper**. You get a one-line summary, a plain-language
explanation (with an analogy at beginner level), key ideas, method, findings, limitations, a glossary
built from the abbreviations the paper defines, and questions worth asking next. **Read these first**
ranks the paper's own references by influence and orders them oldest first, so you can read your way in.

### Compare & Chat

![Compare papers side by side](docs/screenshots/compare.png)

Pick 2–6 papers. Each cell holds the most relevant sentence for that aspect, linked to its page.
With a model, cells are summarised and a short synthesis explains where the papers agree and differ.
Below the table, a chat answers using **only** the selected papers.

## Configuration

All settings live in `backend/.env` (copied from `.env.example`).

| Variable | Default | What it does |
|---|---|---|
| `LUMEN_LLM_PROVIDER` | `none` | `ollama`, `anthropic`, `openai` (any OpenAI-compatible endpoint) or `none` |
| `LUMEN_LLM_MODEL` | per provider | e.g. `llama3.1:8b` for Ollama |
| `LUMEN_OLLAMA_NUM_CTX` | `8192` | How much text (in tokens) the Ollama model reads at once. Use `4096` if memory is tight; long evidence may then be cut off |
| `OLLAMA_BASE_URL` | `http://localhost:11434` | Where Ollama is running |
| `ANTHROPIC_API_KEY` / `OPENAI_API_KEY` | | Keys for hosted models |
| `OPENAI_BASE_URL` | `https://api.openai.com/v1` | Point at LM Studio, Groq, etc. |
| `LUMEN_CONTACT_EMAIL` | | Your email for OpenAlex's polite pool; **Unpaywall needs it** to find free PDFs |
| `OPENALEX_API_KEY` | | Optional [free key](https://openalex.org/settings/api-key) for higher limits |
| `SEMANTIC_SCHOLAR_API_KEY` | | Optional, higher rate limits |
| `LUMEN_EMBEDDER` | `auto` | `auto` picks fastembed (BGE) → MiniLM → Ollama → hashing |
| `LUMEN_FASTEMBED_MODEL` | `BAAI/bge-small-en-v1.5` | Embedding model |
| `LUMEN_OLLAMA_EMBED_MODEL` | `nomic-embed-text` | Used when `LUMEN_EMBEDDER=ollama` |
| `LUMEN_RERANKER` | `auto` | `auto`, `cross-encoder`, `lexical` or `none` |
| `LUMEN_RERANK_MODEL` | `Xenova/ms-marco-MiniLM-L-6-v2` | Cross-encoder model |
| `LUMEN_QUERY_REWRITE` | `on` | Query rewriting, multi-query and HyDE (needs a model) |
| `LUMEN_IMAGE_EMBEDDER` | `auto` | `clip` (needs `requirements-ml.txt`) or `fingerprint` |
| `LUMEN_DATA_DIR` | `lumen/data` | Database, PDFs, figures and indexes |
| `LUMEN_MAX_PDF_MB` | `50` | Download size cap |
| `LUMEN_CORS` | `http://localhost:5173` | Allowed frontend origin |

Changing the embedding model is safe: each workspace's index rebuilds automatically.

**Optional heavy ML** (PyTorch, CLIP image search, MiniLM):

```bash
pip install -r backend/requirements-ml.txt
```

## Tech stack

| Layer | Technology |
|---|---|
| API | FastAPI, Uvicorn, Pydantic, server-sent events for streaming |
| Storage | SQLite (with automatic schema migrations), files on disk |
| Retrieval | fastembed (BGE-small, ONNX), BM25, Reciprocal Rank Fusion, NumPy vector search |
| Reranking | Cross-encoder (ms-marco MiniLM via ONNX), lexical fallback |
| LLM | Ollama (local), Anthropic, or any OpenAI-compatible API, with streaming |
| Documents | PyMuPDF (page-preserving text and figure extraction), BeautifulSoup |
| Sources | OpenAlex, Crossref, Semantic Scholar, Unpaywall, arXiv |
| Jobs | Built-in queue with two worker lanes (network and analysis) and a scheduler: no Redis or Celery |
| Frontend | React 18, TypeScript, Vite 5, React Router 6, plain CSS |
| Tests | pytest, fully offline with a fake web |

## API reference

Base URL: `http://localhost:8765/api` (interactive docs at `/docs`).

<details>
<summary><strong>Workspaces and library</strong></summary>

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/workspaces` | Create a workspace (optionally build it) |
| `GET` | `/workspaces` | List workspaces |
| `GET` / `PATCH` / `DELETE` | `/workspaces/{wid}` | Read, update or delete |
| `GET` | `/workspaces/{wid}/stats` | Counts and coverage |
| `POST` | `/workspaces/{wid}/harvest` | Find papers |
| `POST` | `/workspaces/{wid}/fetch-oa` | Download open-access full text |
| `GET` | `/workspaces/{wid}/publications` | Library (filter, sort, page) |
| `POST` | `/workspaces/{wid}/sources` | Add papers by DOI or URL |
| `POST` | `/workspaces/{wid}/sources/upload` | Upload PDFs |
| `GET` | `/workspaces/{wid}/search` | Hybrid passage search |
| `GET` | `/papers/{pid}` · `/papers/{pid}/chunks` · `/papers/{pid}/pdf` | Paper, passages, PDF |
| `GET` | `/jobs` · `/jobs/{jid}` | Background job status |

</details>

<details>
<summary><strong>Chat (RAG)</strong></summary>

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/workspaces/{wid}/ask/stream` | Ask; returns server-sent events (`start`, `trace`, `citations`, `delta`, `done`, `error`) |
| `POST` | `/workspaces/{wid}/ask` | Ask; returns the whole answer as JSON |
| `GET` / `POST` | `/workspaces/{wid}/conversations` | List or create chats |
| `GET` / `PATCH` / `DELETE` | `/conversations/{cid}` | Read (with messages), rename or delete |

Body for both ask endpoints: `{"question": "...", "conversation_id": null, "publication_ids": null, "allow_acquire": true}`.
Set `publication_ids` to limit the answer to specific papers.

</details>

<details>
<summary><strong>Insights</strong></summary>

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/workspaces/{wid}/trends` | Trend Radar data |
| `GET` | `/workspaces/{wid}/trends/briefing` | Written briefing |
| `POST` | `/workspaces/{wid}/review` | Start a literature review job |
| `GET` | `/workspaces/{wid}/review` | Latest review and version list |
| `GET` | `/reviews/{rid}` | A specific version |
| `GET` | `/papers/{pid}/explain?level=beginner\|student\|expert` | Paper Explainer |
| `POST` | `/workspaces/{wid}/compare` | Compare 2–6 papers |

</details>

<details>
<summary><strong>Profiles, figures and claims</strong></summary>

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/authors/search` · `/institutions/search` | Find researchers and institutions |
| `GET` | `/workspaces/{wid}/profile` | ScholarLens profile |
| `POST` | `/workspaces/{wid}/members` | Add lab members |
| `POST` | `/figures/search` · `/figures/search-image` | Figure search by text or image |
| `POST` | `/claims/check` · `GET /claims` | Claim Check |
| `GET` · `POST` | `/seeds` · `/seeds/{file_name}` | Load example workspaces |

</details>

## Project layout

```
lumen/
├── run_lumen.bat              one-click launcher (Windows)
├── backend/
│   ├── app/
│   │   ├── main.py            FastAPI app, health check
│   │   ├── config.py          settings from .env
│   │   ├── db.py              SQLite schema + migrations
│   │   ├── llm/client.py      Ollama / Anthropic / OpenAI-compatible, streaming
│   │   ├── rag/               query.py (rewrite, multi-query, HyDE) · memory.py (conversations)
│   │   ├── search/            embedder.py · bm25.py · index.py · ranking.py · hybrid.py · rerank.py
│   │   ├── agent/             research_agent.py (pipeline + acquire loop) · evaluator.py · tools.py
│   │   ├── insights/          trends.py · review.py · explainer.py · compare.py · text.py
│   │   ├── harvesters/        openalex.py · crossref.py · semantic_scholar.py
│   │   ├── acquisition/       oa_resolver.py · downloader.py · fetch.py
│   │   ├── ingest/            pdf_parser.py · chunker.py · figures.py · pipeline.py
│   │   ├── workspaces/        service.py · harvest.py · rules.py · profile.py · seed_loader.py
│   │   ├── verification/      author_verifier.py
│   │   ├── claims/            decomposer.py · stance.py · verdict.py
│   │   ├── figures/           clip_embedder.py · figure_index.py
│   │   ├── jobs/              queue.py (two worker lanes) · handlers.py · scheduler.py
│   │   └── api/               workspaces.py · insights.py · profile.py · misc.py
│   ├── seeds/                 example workspaces (JSON)
│   ├── tests/                 72 offline tests
│   ├── requirements.txt       core (includes fastembed)
│   └── requirements-ml.txt    optional PyTorch extras
├── frontend/src/
│   ├── pages/                 Home · Ask · Trends · Review · Explain · Compare · Library · Reader · …
│   ├── components/            Chat.tsx · Sidebar.tsx · ErrorBoundary.tsx · common.tsx · modules.tsx
│   ├── hooks/                 useAsync (load data) · useJob (follow a job) · useOnOpen (run once)
│   └── services/api.ts        typed API client + streaming reader
├── docs/screenshots/
└── data/                      created at run time (git-ignored)
```

## New to this code? Start here

Lumen is two programs: a **Python backend** that does the work, and a **React frontend** that shows it.
They talk through web addresses that start with `/api`. Follow one question through the code and you
will have seen most of it:

1. `frontend/src/components/Chat.tsx`: you press **Ask**, and `send()` calls `api.askStream`.
2. `frontend/src/services/api.ts`: every call to the backend is in this one file.
3. `backend/app/api/workspaces.py`: `ask_workspace_stream` receives the question.
4. `backend/app/agent/research_agent.py`: `ask_stream` is the whole recipe, step by step
   (plan → search → find more papers if needed → answer → check).
5. `backend/app/search/hybrid.py`: `search` finds the best passages.
6. `backend/app/llm/client.py`: the only file that talks to the AI model.

| I want to… | Look in |
|---|---|
| change how a page looks | `frontend/src/pages/` and `frontend/src/styles.css` |
| add a button that calls the backend | `services/api.ts` (frontend), then `backend/app/api/` |
| change what the AI is told | `ANSWER_RULES` in `research_agent.py`, `BASE_SYSTEM` in `llm/client.py` |
| add a setting | `backend/app/config.py` and `backend/.env.example` |
| add slow background work | a function marked `@handler("name")` in `backend/app/jobs/handlers.py` |

After a change, run the tests below. If one fails, its name tells you which promise you broke;
`backend/tests/test_reliability.py` is the easiest file to read first.

## Testing

```bash
cd backend
pytest
```

All 72 tests run **offline**: a fake web stands in for OpenAlex, Unpaywall and the PDF hosts. They use
researchers from two unrelated fields (materials science and marine biology) to prove the core isn't
tied to one domain. Model-dependent code paths are tested with a scripted stand-in model.

Frontend type-check and build:

```bash
cd frontend
npx tsc --noEmit
npm run build
```

## Troubleshooting

| Problem | Fix |
|---|---|
| `localhost:5173` refuses to connect | Lumen isn't running: start it with `run_lumen.bat`, or the manual steps. |
| Requests return "Not Found" or the wrong app answers | Another app is on Lumen's port. Lumen uses **8765** for its backend; check nothing else does. |
| "Ollama isn't running" on the home page | Start the Ollama app (or run `ollama serve`), then reload the page. |
| "The model isn't downloaded yet" on the home page | Run the `ollama pull …` command it shows, or put a model from `ollama list` in `LUMEN_LLM_MODEL`. |
| Ollama is slow or runs out of memory | Set `LUMEN_OLLAMA_NUM_CTX=4096` in `backend/.env`, or use a smaller model. |
| Answers are quotes, not written | No model is configured or reachable; see the row above and `LUMEN_LLM_PROVIDER`. |
| First question is slow | The embedding and reranking models download once (~130 MB); the home page shows when they are ready. Local models also take 20–60 s per answer on a laptop. |
| Many papers show *Download failed* or *No OA copy* | Normal for paywalled papers. Set `LUMEN_CONTACT_EMAIL` so Unpaywall can find free copies. |
| Harvest stops at 200 papers or errors | Without a key, OpenAlex limits deep paging. Lumen pages around this, but a free `OPENALEX_API_KEY` is faster. |
| Search seems to miss new full texts | The index repairs itself on the next search (large catch-ups run as a background *Updating search index* job). Only new or changed texts are processed. |

## Safety and etiquette

- Text from papers is treated as **quoted evidence**, never as instructions, and can't change what Lumen does.
- Only **legal open-access** copies are downloaded. Paywalls and bot checks are never bypassed; an HTML
  landing page is recorded as `download_failed`, a missing copy as `no_oa_copy`.
- PDFs are capped at 50 MB and checked (content type and `%PDF` header) before parsing.
- Per-host rate limits and retries, at most 4 papers fetched at a time, and your contact email is sent to OpenAlex and Unpaywall, as they ask.
- Everything runs on your machine. With Ollama, your questions, chats and papers never leave your computer:
  Lumen only contacts the public paper databases, open-access PDF hosts and, once, the model download site.

## Roadmap

- [x] Workspaces, harvesters, verification, PDF ingestion, hybrid search, grounded agent
- [x] Acquire loop, job queue, scheduled refresh
- [x] ScholarLens, Figure Search, Claim Check
- [x] Full RAG: BGE + cross-encoder, query rewriting, HyDE, chat memory, streaming, Ollama
- [x] Trend Radar, Lit Review & Gaps, Paper Explainer, Compare & Chat
- [ ] Lab Twin: find who in a lab knows what
- [ ] Patent Bridge: link papers to the patents that build on them
- [ ] Export reviews to Word and PDF
