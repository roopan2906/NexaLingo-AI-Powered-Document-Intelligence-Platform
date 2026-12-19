"""Application configuration, loaded from environment variables / .env."""
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=(".env", "../.env"), env_file_encoding="utf-8", extra="ignore")

    app_name: str = "NexaLingo"
    environment: Literal["development", "production", "test"] = "development"
    debug: bool = False

    # --- Database -------------------------------------------------------
    # PostgreSQL in production, e.g. postgresql+psycopg2://user:pass@localhost:5432/nexalingo
    database_url: str = f"sqlite:///{BACKEND_DIR / 'nexalingo.db'}"
    auto_create_tables: bool | None = None  # default: True for SQLite only

    # --- Security -------------------------------------------------------
    secret_key: str = "dev-only-insecure-secret-change-me"
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 60 * 12
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    rate_limit_enabled: bool = True
    rate_limit_per_minute: int = 240
    auth_rate_limit_per_minute: int = 20

    # --- Storage --------------------------------------------------------
    upload_dir: Path = BACKEND_DIR / "uploads"
    vector_dir: Path = BACKEND_DIR / "data" / "vectors"
    report_dir: Path = BACKEND_DIR / "data" / "reports"
    max_upload_mb: int = 25
    max_files_per_upload: int = 10
    allowed_extensions: str = "pdf,docx,txt,png,jpg,jpeg"
    processing_timeout_seconds: int = 600

    # --- AI / NLP -------------------------------------------------------
    # auto: use Hugging Face models when loadable, otherwise documented lightweight fallbacks
    # transformers: require HF models (endpoints return 503 when unavailable)
    # lightweight: never load transformer models
    ai_mode: Literal["auto", "transformers", "lightweight"] = "auto"
    hf_allow_download: bool = True
    hf_connect_timeout: float = 3.0
    summarizer_model: str = "sshleifer/distilbart-cnn-12-6"
    qa_model: str = "google/flan-t5-base"
    embedding_model: str = "sentence-transformers/all-MiniLM-L6-v2"
    zero_shot_model: str = "typeform/distilbert-base-uncased-mnli"
    ner_model: str = "dslim/bert-base-NER"
    translation_model: str = "facebook/nllb-200-distilled-600M"
    spacy_model: str = "en_core_web_sm"
    chunk_size_chars: int = 900
    chunk_overlap_chars: int = 150
    rag_top_k: int = 5

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def allowed_extension_set(self) -> set[str]:
        return {e.strip().lower() for e in self.allowed_extensions.split(",") if e.strip()}

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024

    @property
    def is_sqlite(self) -> bool:
        return self.database_url.startswith("sqlite")

    @property
    def should_auto_create(self) -> bool:
        return self.is_sqlite if self.auto_create_tables is None else self.auto_create_tables


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
