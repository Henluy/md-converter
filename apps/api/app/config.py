"""Application settings, loaded from the repo-root .env file."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Repo root: apps/api/app/config.py -> three levels up
REPO_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    """Strongly-typed settings; reads .env at repo root, then process env."""

    model_config = SettingsConfigDict(
        env_file=REPO_ROOT / ".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # --- Database --------------------------------------------------------
    database_url: str = Field(
        ...,
        description=(
            "Postgres connection string. asyncpg-compatible "
            "(postgresql+asyncpg://...) or stdlib (postgresql://...) — "
            "we normalise it to asyncpg in db.py."
        ),
    )

    # --- API -------------------------------------------------------------
    api_host: str = "0.0.0.0"  # noqa: S104 — listen on all in container
    api_port: int = 8000
    data_dir: Path = Field(default=REPO_ROOT / "data")
    max_file_size_mb: int = 100
    max_job_size_mb: int = 500
    max_files_per_job: int = 50
    job_timeout_seconds: int = 300

    # --- Upload validation (BRIEF §10) -----------------------------------
    allowed_extensions: str = ".epub,.pdf,.docx,.html,.txt"
    # MIME types accepted by libmagic, mapped 1:1 to extensions when checked.
    allowed_mime_types: str = (
        "application/epub+zip,"
        "application/pdf,"
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document,"
        "text/html,"
        "text/plain"
    )

    # Markdown is the accepted *input* when exporting (markdown → PDF/DOCX/EPUB).
    # libmagic sniffs markdown as text/plain, so the MIME set mirrors that.
    export_input_extensions: str = ".md,.markdown"
    export_input_mime_types: str = "text/plain,text/markdown,text/x-markdown"

    @field_validator("data_dir", mode="after")
    @classmethod
    def _anchor_data_dir(cls, value: Path) -> Path:
        """A relative DATA_DIR (``./data`` in .env) is anchored at the repo root.

        It used to resolve against the process's working directory: dev.sh
        starts the API and the worker from apps/api, so the data silently
        landed in apps/api/data, and a process started elsewhere could not
        find the files the other one wrote.
        """
        return value if value.is_absolute() else (REPO_ROOT / value).resolve()

    @property
    def allowed_extensions_set(self) -> frozenset[str]:
        return frozenset(
            ext.strip().lower() for ext in self.allowed_extensions.split(",") if ext.strip()
        )

    @property
    def export_input_extensions_set(self) -> frozenset[str]:
        return frozenset(
            ext.strip().lower()
            for ext in self.export_input_extensions.split(",")
            if ext.strip()
        )

    @property
    def export_input_mime_types_set(self) -> frozenset[str]:
        return frozenset(
            mt.strip().lower()
            for mt in self.export_input_mime_types.split(",")
            if mt.strip()
        )

    @property
    def allowed_mime_types_set(self) -> frozenset[str]:
        return frozenset(
            mt.strip().lower() for mt in self.allowed_mime_types.split(",") if mt.strip()
        )

    # --- Redis / Celery --------------------------------------------------
    redis_url: str = "redis://localhost:6379/0"
    celery_broker_url: str = "redis://localhost:6379/0"
    celery_result_backend: str = "redis://localhost:6379/1"
    celery_task_always_eager: bool = False
    celery_task_soft_time_limit: int = 300
    celery_task_time_limit: int = 360

    # --- Conversion ------------------------------------------------------
    # OCR for scanned PDFs is opt-in: it's slow and needs the ocrmypdf /
    # tesseract system binaries. When off, scanned PDFs fail with a clear
    # "OCR is disabled" message instead of being silently dropped.
    enable_ocr: bool = False
    ocr_language: str = "eng"
    # Engine pandoc uses for markdown → PDF export. WeasyPrint (HTML/CSS) avoids
    # a multi-GB LaTeX toolchain; swap to a LaTeX engine for heavy math/typography.
    export_pdf_engine: str = "weasyprint"
    # Explicit pandoc binary. Ignored (with a warning) when it does not exist,
    # so a stale path in .env falls back to the pandoc found on PATH.
    pandoc_path: str | None = None

    # --- Security --------------------------------------------------------
    cors_origins: str = "http://localhost:3000"
    rate_limit_per_minute: int = 60
    log_level: str = "INFO"

    # --- Misc ------------------------------------------------------------
    environment: str = Field(default="development")

    @property
    def cors_origins_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def async_database_url(self) -> str:
        """Ensure the SQLAlchemy URL uses the asyncpg driver."""
        if self.database_url.startswith("postgresql+asyncpg://"):
            return self.database_url
        if self.database_url.startswith("postgresql://"):
            return self.database_url.replace(
                "postgresql://", "postgresql+asyncpg://", 1
            )
        if self.database_url.startswith("postgresql+psycopg://"):
            return self.database_url.replace(
                "postgresql+psycopg://", "postgresql+asyncpg://", 1
            )
        return self.database_url

    @property
    def sync_database_url(self) -> str:
        """SQLAlchemy URL using the psycopg (3.x) sync driver — used by the worker."""
        if self.database_url.startswith("postgresql+psycopg://"):
            return self.database_url
        if self.database_url.startswith("postgresql://"):
            return self.database_url.replace(
                "postgresql://", "postgresql+psycopg://", 1
            )
        if self.database_url.startswith("postgresql+asyncpg://"):
            return self.database_url.replace(
                "postgresql+asyncpg://", "postgresql+psycopg://", 1
            )
        return self.database_url


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Cached settings accessor — call this everywhere."""
    return Settings()
