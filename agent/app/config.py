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


def _float_env(name: str, default: float) -> float:
    try:
        return float(_env(name, str(default)))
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

        # Optional independent reviewer/verifier model. Missing values fall back
        # to the primary chat provider so existing installations keep working.
        self.reviewer_llm_base_url = _env("REVIEWER_LLM_BASE_URL") or self.llm_base_url
        self.reviewer_llm_api_key = _env("REVIEWER_LLM_API_KEY") or self.llm_api_key
        self.reviewer_llm_model = (
            _env("REVIEWER_LLM_MODEL")
            or self.llm_reasoning_model
            or self.llm_chat_model
        )
        # Fast reviewer tier: non-reasoning model for routine critic/claim
        # checks; unresolved claims can escalate to the reasoning reviewer above.
        self.fast_reviewer_llm_base_url = (
            _env("FAST_REVIEWER_LLM_BASE_URL") or self.llm_base_url
        )
        self.fast_reviewer_llm_api_key = (
            _env("FAST_REVIEWER_LLM_API_KEY") or self.llm_api_key
        )
        self.fast_reviewer_llm_model = (
            _env("FAST_REVIEWER_LLM_MODEL") or self.llm_chat_model
        )

        self.embedding_base_url = _env("EMBEDDING_BASE_URL").rstrip("/")
        self.embedding_api_key = _env("EMBEDDING_API_KEY")
        self.embedding_model = _env("EMBEDDING_MODEL")
        self.embedding_dim = _int_env("EMBEDDING_DIM", 1024)

        self.rerank_base_url = _env("RERANK_BASE_URL").rstrip("/")
        self.rerank_api_key = _env("RERANK_API_KEY")
        self.rerank_model = _env("RERANK_MODEL")

        self.openalex_email = _env("OPENALEX_EMAIL")
        self.openalex_api_key = _env("OPENALEX_API_KEY")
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
        self.agent_max_queries = max(1, min(10, _int_env("AGENT_MAX_QUERIES", 6)))
        self.agent_openalex_query_limit = max(
            1, min(10, _int_env("AGENT_OPENALEX_QUERY_LIMIT", 3))
        )
        self.agent_crossref_query_limit = max(
            1, min(10, _int_env("AGENT_CROSSREF_QUERY_LIMIT", 6))
        )
        self.agent_arxiv_query_limit = max(
            1, min(10, _int_env("AGENT_ARXIV_QUERY_LIMIT", 4))
        )
        self.agent_openalex_min_interval_seconds = max(
            0.0, _float_env("AGENT_OPENALEX_MIN_INTERVAL_SECONDS", 0.6)
        )
        self.agent_crossref_min_interval_seconds = max(
            0.0, _float_env("AGENT_CROSSREF_MIN_INTERVAL_SECONDS", 0.4)
        )
        self.agent_arxiv_min_interval_seconds = max(
            0.0, _float_env("AGENT_ARXIV_MIN_INTERVAL_SECONDS", 0.5)
        )
        self.agent_semantic_scholar_min_interval_seconds = max(
            0.0,
            _float_env("AGENT_SEMANTIC_SCHOLAR_MIN_INTERVAL_SECONDS", 1.5),
        )
        self.llm_chat_http_retries = max(2, min(6, _int_env("LLM_CHAT_HTTP_RETRIES", 4)))
        self.agent_section_write_max_tokens = max(
            300, min(2000, _int_env("AGENT_SECTION_WRITE_MAX_TOKENS", 800))
        )
        self.agent_critic_revision_max_tokens = max(
            800, min(6000, _int_env("AGENT_CRITIC_REVISION_MAX_TOKENS", 2600))
        )
        self.agent_max_chunks_per_paper = max(1, _int_env("AGENT_MAX_CHUNKS_PER_PAPER", 2))
        self.agent_max_fulltext_papers = max(0, _int_env("AGENT_MAX_FULLTEXT_PAPERS", 3))
        self.agent_fulltext_candidate_papers = max(
            1, _int_env("AGENT_FULLTEXT_CANDIDATE_PAPERS", 6)
        )
        self.agent_citation_expansion_enabled = _bool_env(
            "AGENT_CITATION_EXPANSION_ENABLED", True
        )
        self.agent_citation_seed_limit = max(
            1, min(5, _int_env("AGENT_CITATION_SEED_LIMIT", 1))
        )
        self.agent_citation_results_per_seed = max(
            1, min(20, _int_env("AGENT_CITATION_RESULTS_PER_SEED", 5))
        )
        self.agent_fulltext_chunks_per_paper = max(1, _int_env("AGENT_FULLTEXT_CHUNKS_PER_PAPER", 5))
        self.agent_evidence_query_limit = max(
            1, min(10, _int_env("AGENT_EVIDENCE_QUERY_LIMIT", 7))
        )
        self.agent_evidence_candidates = max(
            8, min(100, _int_env("AGENT_EVIDENCE_CANDIDATES", 24))
        )
        self.agent_evidence_rerank_top_n = max(
            4, min(50, _int_env("AGENT_EVIDENCE_RERANK_TOP_N", 12))
        )
        self.agent_evidence_top_k = max(
            4, min(50, _int_env("AGENT_EVIDENCE_TOP_K", 8))
        )
        self.agent_evidence_mmr_lambda = min(
            1.0, max(0.0, _float_env("AGENT_EVIDENCE_MMR_LAMBDA", 0.7))
        )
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
        self.agent_claim_verification_enabled = _bool_env(
            "AGENT_CLAIM_VERIFICATION_ENABLED", True
        )
        self.agent_claim_repair_enabled = _bool_env(
            "AGENT_CLAIM_REPAIR_ENABLED", True
        )
        self.agent_claim_repair_max_claims = max(
            0, min(20, _int_env("AGENT_CLAIM_REPAIR_MAX_CLAIMS", 8))
        )
        self.agent_claim_repair_max_deletions = max(
            0, min(10, _int_env("AGENT_CLAIM_REPAIR_MAX_DELETIONS", 2))
        )
        self.agent_claim_verification_max_claims = max(
            1, _int_env("AGENT_CLAIM_VERIFICATION_MAX_CLAIMS", 30)
        )
        self.agent_claim_escalation_confidence = min(
            1.0, max(0.0, _float_env("AGENT_CLAIM_ESCALATION_CONFIDENCE", 0.8))
        )
        self.agent_claim_prefilter_enabled = _bool_env(
            "AGENT_CLAIM_PREFILTER_ENABLED", True
        )
        self.agent_claim_prefilter_min_overlap = min(
            1.0, max(0.0, _float_env("AGENT_CLAIM_PREFILTER_MIN_OVERLAP", 0.5))
        )
        self.agent_claim_prefilter_max_citations = max(
            1, _int_env("AGENT_CLAIM_PREFILTER_MAX_CITATIONS", 1)
        )
        self.agent_claim_prefilter_confidence = min(
            1.0, max(0.0, _float_env("AGENT_CLAIM_PREFILTER_CONFIDENCE", 0.75))
        )
        self.agent_fast_reviewer_enabled = _bool_env(
            "AGENT_FAST_REVIEWER_ENABLED", False
        )
        self.agent_auto_confirm_outline = _bool_env(
            "AGENT_AUTO_CONFIRM_OUTLINE", False
        )
        self.agent_section_writing_enabled = _bool_env(
            "AGENT_SECTION_WRITING_ENABLED", True
        )
        self.agent_max_write_sections = max(
            2, min(20, _int_env("AGENT_MAX_WRITE_SECTIONS", 8))
        )
        self.agent_section_source_papers = max(
            2, min(50, _int_env("AGENT_SECTION_SOURCE_PAPERS", 8))
        )
        self.agent_section_evidence = max(
            2, min(50, _int_env("AGENT_SECTION_EVIDENCE", 8))
        )
        self.agent_section_retrieval_enabled = _bool_env(
            "AGENT_SECTION_RETRIEVAL_ENABLED", True
        )
        self.agent_section_retrieval_candidates = max(
            4, min(50, _int_env("AGENT_SECTION_RETRIEVAL_CANDIDATES", 12))
        )
        self.agent_section_retrieval_rerank = _bool_env(
            "AGENT_SECTION_RETRIEVAL_RERANK", False
        )
        self.agent_pdf_reserve_min = max(
            0, min(5, _int_env("AGENT_PDF_RESERVE_MIN", 2))
        )
        self.agent_rerank_extra_candidates = max(
            0, min(20, _int_env("AGENT_RERANK_EXTRA_CANDIDATES", 6))
        )
        self.agent_section_concurrency = max(
            1, min(6, _int_env("AGENT_SECTION_CONCURRENCY", 2))
        )
        self.agent_critic_enabled = _bool_env("AGENT_CRITIC_ENABLED", True)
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
        self.graph_version = "phase1-v4"
        self.prompt_version = "phase1-2026-12-20-rag"

        self.chat_timeout_seconds = 180
        self.reviewer_llm_timeout_seconds = max(
            15, _int_env("REVIEWER_LLM_TIMEOUT_SECONDS", 180)
        )
        # Reasoning-style reviewer models can spend most of the completion
        # budget on reasoning_content before producing final JSON.
        self.reviewer_llm_max_tokens = max(
            1000, min(32000, _int_env("REVIEWER_LLM_MAX_TOKENS", 16000))
        )
        self.fast_reviewer_llm_timeout_seconds = max(
            15, _int_env("FAST_REVIEWER_LLM_TIMEOUT_SECONDS", 180)
        )
        self.fast_reviewer_llm_max_tokens = max(
            500, min(16000, _int_env("FAST_REVIEWER_LLM_MAX_TOKENS", 4000))
        )
        self.embedding_timeout_seconds = 90
        self.rerank_timeout_seconds = 90
        self.search_timeout_seconds = 25


settings = Settings()
