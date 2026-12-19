from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(PROJECT_ROOT / ".env", override=False)


def _env(name: str, default: str = "") -> str:
    value = os.getenv(name)
    return default if value is None else value.strip()


def _int_env(name: str, default: int) -> int:
    try:
        return int(_env(name, str(default)))
    except ValueError:
        return default


def _bool_env(name: str, default: bool = False) -> bool:
    value = _env(name, "true" if default else "false").lower()
    return value in {"1", "true", "yes", "on"}


class Settings:
    """Runtime configuration loaded from the project .env (never logged)."""

    def __init__(self) -> None:
        self.app_env = _env("APP_ENV", "dev")
        self.llm_base_url = _env("LLM_BASE_URL").rstrip("/")
        self.llm_api_key = _env("LLM_API_KEY")
        self.llm_chat_model = _env("LLM_CHAT_MODEL")
        self.llm_reasoning_model = _env("LLM_REASONING_MODEL", self.llm_chat_model)

        self.embedding_base_url = _env("EMBEDDING_BASE_URL").rstrip("/")
        self.embedding_api_key = _env("EMBEDDING_API_KEY")
        self.embedding_model = _env("EMBEDDING_MODEL")
        self.embedding_dim = _int_env("EMBEDDING_DIM", 1024)

        self.rerank_base_url = _env("RERANK_BASE_URL").rstrip("/")
        self.rerank_api_key = _env("RERANK_API_KEY")
        self.rerank_model = _env("RERANK_MODEL")

        self.openalex_email = _env("OPENALEX_EMAIL")
        self.crossref_mailto = _env("OPENALEX_EMAIL") or _env("UNPAYWALL_EMAIL")
        self.semantic_scholar_api_key = _env("SEMANTIC_SCHOLAR_API_KEY")

        self.milvus_uri = _env("MILVUS_URI", "http://localhost:19530")
        self.milvus_collection = _env("MILVUS_COLLECTION", "paper_chunks")

        self.minio_endpoint = _env("MINIO_ENDPOINT", "http://localhost:9000").rstrip("/")
        self.minio_access_key = _env("MINIO_ACCESS_KEY")
        self.minio_secret_key = _env("MINIO_SECRET_KEY")
        self.minio_bucket_exports = _env("MINIO_BUCKET_EXPORTS", "ai4research-exports")

        self.agent_internal_token = _env("AGENT_INTERNAL_TOKEN")
        self.agent_max_concurrent_runs = max(1, _int_env("AGENT_MAX_CONCURRENT_RUNS", 2))
        self.agent_max_papers = max(2, _int_env("AGENT_MAX_PAPERS", 6))
        self.agent_max_queries = max(1, _int_env("AGENT_MAX_QUERIES", 3))
        self.agent_max_chunks_per_paper = max(1, _int_env("AGENT_MAX_CHUNKS_PER_PAPER", 2))
        self.agent_max_fulltext_papers = max(0, _int_env("AGENT_MAX_FULLTEXT_PAPERS", 2))
        self.agent_fulltext_chunks_per_paper = max(1, _int_env("AGENT_FULLTEXT_CHUNKS_PER_PAPER", 3))
        self.agent_fulltext_timeout_seconds = max(10, _int_env("AGENT_FULLTEXT_TIMEOUT_SECONDS", 60))
        self.agent_fulltext_max_bytes = max(1024 * 1024, _int_env("AGENT_FULLTEXT_MAX_BYTES", 20 * 1024 * 1024))
        self.agent_fulltext_max_pages = max(1, _int_env("AGENT_FULLTEXT_MAX_PAGES", 30))
        self.agent_fulltext_max_chars = max(5000, _int_env("AGENT_FULLTEXT_MAX_CHARS", 80000))
        self.agent_grobid_url = _env("AGENT_GROBID_URL").rstrip("/")
        self.agent_grobid_timeout_seconds = max(10, _int_env("AGENT_GROBID_TIMEOUT_SECONDS", 120))
        self.agent_parser_sandbox_enabled = _bool_env("AGENT_PARSER_SANDBOX_ENABLED", False)
        self.agent_parser_image = _env("AGENT_PARSER_IMAGE", "ai4research-pdf-parser:local") or "ai4research-pdf-parser:local"
        self.agent_parser_docker_path = _env("AGENT_PARSER_DOCKER_PATH", "docker") or "docker"
        self.agent_parser_timeout_seconds = max(10, _int_env("AGENT_PARSER_TIMEOUT_SECONDS", 120))
        self.agent_parser_memory_mb = max(128, _int_env("AGENT_PARSER_MEMORY_MB", 512))
        self.agent_parser_pids_limit = max(16, _int_env("AGENT_PARSER_PIDS_LIMIT", 128))
        self.agent_parser_pool_enabled = _bool_env("AGENT_PARSER_POOL_ENABLED", False)
        self.agent_parser_pool_idle_seconds = max(
            60, _int_env("AGENT_PARSER_POOL_IDLE_SECONDS", 1800)
        )
        self.agent_instance_id = _env("AGENT_INSTANCE_ID")
        self.agent_ocr_enabled = _bool_env("AGENT_OCR_ENABLED", False)
        self.agent_ocr_languages = _env("AGENT_OCR_LANGUAGES", "eng") or "eng"
        self.agent_ocr_min_text_chars = max(0, _int_env("AGENT_OCR_MIN_TEXT_CHARS", 800))
        self.agent_ocr_max_pages = max(1, _int_env("AGENT_OCR_MAX_PAGES", 10))
        self.agent_ocr_dpi = max(100, min(400, _int_env("AGENT_OCR_DPI", 200)))
        self.agent_ocr_timeout_seconds = max(30, _int_env("AGENT_OCR_TIMEOUT_SECONDS", 120))
        self.agent_ocr_tesseract_path = _env("AGENT_OCR_TESSERACT_PATH")
        self.agent_ocr_pdftoppm_path = _env("AGENT_OCR_PDFTOPPM_PATH")
        self.agent_ocr_tessdata_dir = _env("AGENT_OCR_TESSDATA_DIR")
        data_dir_value = _env("AGENT_DATA_DIR", str(PROJECT_ROOT / "agent" / ".data"))
        data_dir = Path(data_dir_value or (PROJECT_ROOT / "agent" / ".data")).expanduser().resolve()
        self.agent_checkpoint_dir = data_dir / "checkpoints"
        self.agent_run_store_dir = data_dir / "runs"
        self.agent_outline_max_chars = max(1000, _int_env("AGENT_OUTLINE_MAX_CHARS", 8000))
        self.agent_token_budget = max(0, _int_env("AGENT_TOKEN_BUDGET", 200000))
        self.agent_auto_retries = max(0, _int_env("AGENT_AUTO_RETRIES", 1))
        self.agent_checkpoint_backend = (
            _env("AGENT_CHECKPOINT_BACKEND", "sqlite").lower() or "sqlite"
        )
        self.agent_postgres_url = _env("AGENT_POSTGRES_URL")
        self.agent_run_store_backend = (
            _env("AGENT_RUN_STORE_BACKEND", "file").lower() or "file"
        )
        recovery_scan = _env("AGENT_RECOVERY_SCAN_SECONDS")
        if recovery_scan:
            self.agent_recovery_scan_seconds = max(0, _int_env("AGENT_RECOVERY_SCAN_SECONDS", 15))
        else:
            self.agent_recovery_scan_seconds = (
                15 if self.agent_checkpoint_backend == "postgres" else 0
            )
        self.redis_host = _env("REDIS_HOST", "localhost")
        self.redis_port = _int_env("REDIS_PORT", 6379)
        self.redis_password = _env("REDIS_PASSWORD")
        self.redis_db = _int_env("REDIS_DB", 0)
        self.agent_schema_version = 1
        self.graph_version = "phase1-v3"
        self.prompt_version = "phase1-2026-12-18-outline"

        self.chat_timeout_seconds = 180
        self.embedding_timeout_seconds = 90
        self.rerank_timeout_seconds = 90
        self.search_timeout_seconds = 25


settings = Settings()
