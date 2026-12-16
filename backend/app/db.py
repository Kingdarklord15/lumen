"""SQLite storage. One shared database; publications are stored once and
joined to workspaces through workspace_publications."""
from __future__ import annotations

import json
import sqlite3
import threading
import time
import uuid
from contextlib import contextmanager
from typing import Any, Iterator

from .config import settings
from .harvesters.base import normalize_title

SCHEMA = """
CREATE TABLE IF NOT EXISTS workspaces (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    type TEXT NOT NULL,              -- researcher | topic | lab | library | patent_watch
    description TEXT DEFAULT '',
    owner TEXT DEFAULT 'local',
    seed_json TEXT DEFAULT '{}',
    rules_json TEXT DEFAULT '{}',
    domain_prompt TEXT DEFAULT '',
    refresh_schedule TEXT DEFAULT 'off',   -- off | weekly | monthly
    last_refreshed_at REAL,
    created_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS publications (
    id TEXT PRIMARY KEY,
    doi TEXT UNIQUE,
    openalex_id TEXT UNIQUE,
    s2_id TEXT,
    title TEXT NOT NULL,
    abstract TEXT DEFAULT '',
    year INTEGER,
    venue TEXT DEFAULT '',
    authors_json TEXT DEFAULT '[]',     -- [{name, openalex_id, institutions:[...]}]
    concepts_json TEXT DEFAULT '[]',
    cited_by_count INTEGER DEFAULT 0,
    referenced_works_json TEXT DEFAULT '[]',
    oa_status TEXT DEFAULT 'unknown',   -- gold | green | hybrid | bronze | closed | unknown
    oa_pdf_url TEXT,
    -- not_attempted | no_oa_copy | download_failed | parse_failed | ingested
    fulltext_state TEXT DEFAULT 'not_attempted',
    pdf_path TEXT,
    source_api TEXT DEFAULT '',
    created_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS workspace_publications (
    workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    publication_id TEXT NOT NULL REFERENCES publications(id) ON DELETE CASCADE,
    verification_score REAL,
    added_by TEXT DEFAULT 'harvest',    -- harvest | user | agent | seed
    added_at REAL NOT NULL,
    PRIMARY KEY (workspace_id, publication_id)
);
CREATE INDEX IF NOT EXISTS idx_wp_pub ON workspace_publications(publication_id);

CREATE TABLE IF NOT EXISTS chunks (
    id TEXT PRIMARY KEY,
    publication_id TEXT NOT NULL REFERENCES publications(id) ON DELETE CASCADE,
    seq INTEGER NOT NULL,
    page INTEGER NOT NULL,
    section TEXT DEFAULT '',
    text TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_chunks_pub ON chunks(publication_id);

CREATE TABLE IF NOT EXISTS figures (
    id TEXT PRIMARY KEY,
    publication_id TEXT NOT NULL REFERENCES publications(id) ON DELETE CASCADE,
    page INTEGER NOT NULL,
    label TEXT DEFAULT '',
    caption TEXT DEFAULT '',
    image_path TEXT NOT NULL,
    clip_vector_ref INTEGER
);
CREATE INDEX IF NOT EXISTS idx_figures_pub ON figures(publication_id);

CREATE TABLE IF NOT EXISTS jobs (
    id TEXT PRIMARY KEY,
    workspace_id TEXT,
    kind TEXT NOT NULL,                 -- harvest | fetch | ingest | refresh | review
    params_json TEXT DEFAULT '{}',
    status TEXT NOT NULL DEFAULT 'queued',   -- queued | running | done | failed
    progress REAL DEFAULT 0,
    log TEXT DEFAULT '',
    result_json TEXT DEFAULT '{}',
    created_at REAL NOT NULL,
    started_at REAL,
    finished_at REAL
);
CREATE INDEX IF NOT EXISTS idx_jobs_ws ON jobs(workspace_id, created_at);

CREATE TABLE IF NOT EXISTS claims (
    id TEXT PRIMARY KEY,
    workspace_id TEXT,
    text TEXT NOT NULL,
    verdict TEXT NOT NULL,
    evidence_json TEXT DEFAULT '[]',
    created_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS reviews (
    id TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL,
    version INTEGER NOT NULL,
    content_md TEXT NOT NULL,
    diff_from_prev TEXT DEFAULT '',
    created_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS members (
    lab_workspace_id TEXT NOT NULL,
    researcher_workspace_id TEXT NOT NULL,
    role TEXT DEFAULT '',
    PRIMARY KEY (lab_workspace_id, researcher_workspace_id)
);

CREATE TABLE IF NOT EXISTS conversations (
    id TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    title TEXT NOT NULL,
    scope_json TEXT DEFAULT '[]',       -- publication ids the chat is limited to ([] = whole workspace)
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_conv_ws ON conversations(workspace_id);

CREATE TABLE IF NOT EXISTS messages (
    id TEXT PRIMARY KEY,
    conversation_id TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
    role TEXT NOT NULL,                 -- user | assistant
    content TEXT NOT NULL,
    payload_json TEXT DEFAULT '{}',     -- assistant: citations, faithfulness, trace, retrieval
    created_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_msg_conv ON messages(conversation_id, created_at);

CREATE TABLE IF NOT EXISTS explanations (
    publication_id TEXT NOT NULL,
    level TEXT NOT NULL,
    content_json TEXT NOT NULL,
    created_at REAL NOT NULL,
    PRIMARY KEY (publication_id, level)
);

CREATE TABLE IF NOT EXISTS patents (
    id TEXT PRIMARY KEY,
    lens_id TEXT UNIQUE,
    title TEXT,
    abstract TEXT,
    assignee TEXT,
    cites_publication_ids TEXT DEFAULT '[]'
);
"""

_local = threading.local()
_init_lock = threading.Lock()
_initialized_for: set[str] = set()


def new_id() -> str:
    return uuid.uuid4().hex[:16]


def now() -> float:
    return time.time()


def _connect() -> sqlite3.Connection:
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(settings.db_path, timeout=30, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")       # reading and writing can happen at the same time
    conn.execute("PRAGMA synchronous=NORMAL")     # safe with WAL, and much faster for many small saves
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


# Columns added after the first release; applied to existing databases on start-up
MIGRATIONS = [
    ("reviews", "data_json", "TEXT DEFAULT '{}'"),
    ("publications", "title_key", "TEXT"),        # simplified title, used to spot duplicate papers quickly
]


def _migrate(conn: sqlite3.Connection) -> None:
    for table, column, decl in MIGRATIONS:
        cols = {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}
        if column not in cols:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {decl}")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_pub_title ON publications(title_key)")
    untagged = conn.execute("SELECT id, title FROM publications WHERE title_key IS NULL").fetchall()
    conn.executemany("UPDATE publications SET title_key=? WHERE id=?",
                     [(normalize_title(p["title"]), p["id"]) for p in untagged])


def init_db() -> None:
    key = str(settings.db_path)
    with _init_lock:
        conn = _connect()
        conn.executescript(SCHEMA)
        _migrate(conn)
        conn.commit()
        conn.close()
        _initialized_for.add(key)


@contextmanager
def get_conn() -> Iterator[sqlite3.Connection]:
    key = str(settings.db_path)
    if key not in _initialized_for:
        init_db()
    conns = getattr(_local, "conns", None)
    if conns is None:
        conns = _local.conns = {}
    conn = conns.get(key)
    if conn is None:
        conn = conns[key] = _connect()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise


def row_to_dict(row: sqlite3.Row | None) -> dict[str, Any] | None:
    if row is None:
        return None
    d = dict(row)
    for k in list(d.keys()):
        if k.endswith("_json"):
            try:
                d[k[:-5]] = json.loads(d.pop(k) or "null")
            except json.JSONDecodeError:
                d[k[:-5]] = None
    return d


def rows(conn: sqlite3.Connection, sql: str, params: tuple | list = ()) -> list[dict[str, Any]]:
    return [row_to_dict(r) for r in conn.execute(sql, params).fetchall()]  # type: ignore[misc]


def one(conn: sqlite3.Connection, sql: str, params: tuple | list = ()) -> dict[str, Any] | None:
    return row_to_dict(conn.execute(sql, params).fetchone())
