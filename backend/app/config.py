"""App settings only. No researcher, field or prompt is hardcoded here:
everything domain-specific lives in a Workspace."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path


def _env(name: str, default: str = "") -> str:
    return os.environ.get(name, default)


def _load_dotenv() -> None:
    """Minimal .env loader (no extra dependency)."""
    for candidate in (Path(__file__).resolve().parents[1] / ".env", Path.cwd() / ".env"):
        if candidate.is_file():
            for line in candidate.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, _, value = line.partition("=")
                os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))
            break


_load_dotenv()


@dataclass
class Settings:
    app_name: str = "Lumen"
    data_dir: Path = field(default_factory=lambda: Path(_env("LUMEN_DATA_DIR", str(Path(__file__).resolve().parents[2] / "data"))))
    contact_email: str = field(default_factory=lambda: _env("LUMEN_CONTACT_EMAIL", ""))
    # LLM: "anthropic", "openai" (any OpenAI-compatible endpoint) or "none" (extractive answers)
    llm_provider: str = field(default_factory=lambda: _env("LUMEN_LLM_PROVIDER", "none"))
    llm_model: str = field(default_factory=lambda: _env("LUMEN_LLM_MODEL", ""))
    anthropic_api_key: str = field(default_factory=lambda: _env("ANTHROPIC_API_KEY", ""))
    openai_api_key: str = field(default_factory=lambda: _env("OPENAI_API_KEY", ""))
    openai_base_url: str = field(default_factory=lambda: _env("OPENAI_BASE_URL", "https://api.openai.com/v1"))
    semantic_scholar_api_key: str = field(default_factory=lambda: _env("SEMANTIC_SCHOLAR_API_KEY", ""))
    # Embeddings: "minilm" (sentence-transformers) or "hashing" (no ML deps)
    embedder: str = field(default_factory=lambda: _env("LUMEN_EMBEDDER", "auto"))
    image_embedder: str = field(default_factory=lambda: _env("LUMEN_IMAGE_EMBEDDER", "auto"))
    max_pdf_mb: int = field(default_factory=lambda: int(_env("LUMEN_MAX_PDF_MB", "50")))
    acquire_max_papers: int = 3
    default_score_cutoff: float = 0.40
    cors_origins: list[str] = field(default_factory=lambda: _env("LUMEN_CORS", "http://localhost:5173").split(","))
    start_worker: bool = field(default_factory=lambda: _env("LUMEN_START_WORKER", "1") == "1")

    @property
    def db_path(self) -> Path:
        return self.data_dir / "lumen.db"

    def workspace_dir(self, workspace_id: str) -> Path:
        p = self.data_dir / "workspaces" / workspace_id
        p.mkdir(parents=True, exist_ok=True)
        return p

    @property
    def global_dir(self) -> Path:
        p = self.data_dir / "global"
        p.mkdir(parents=True, exist_ok=True)
        return p

    @property
    def papers_dir(self) -> Path:
        # PDFs are shared across workspaces (a paper is ingested once)
        p = self.data_dir / "papers"
        p.mkdir(parents=True, exist_ok=True)
        return p

    @property
    def figures_dir(self) -> Path:
        p = self.data_dir / "figures"
        p.mkdir(parents=True, exist_ok=True)
        return p

    @property
    def user_agent(self) -> str:
        mail = f" (mailto:{self.contact_email})" if self.contact_email else ""
        return f"Lumen/0.1{mail}"


settings = Settings()


def reset_settings(**overrides) -> Settings:
    """Used by tests to point the app at a temp data dir."""
    global settings
    s = Settings()
    for k, v in overrides.items():
        setattr(s, k, v)
    settings.__dict__.update(s.__dict__)
    return settings
