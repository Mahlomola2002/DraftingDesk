"""Application settings.

Single source of truth for configuration, loaded from environment variables / `.env`.
Covers the Ollama endpoint and model names, the embedding model, where ADK sessions
and the Chroma template index are persisted, and workflow limits (critique retry cap,
retrieval top-k). Everything else imports `get_settings()` instead of reading env vars.
"""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_name: str = "proposal-agent-backend"

    # Ollama
    ollama_api_base: str = "http://localhost:11434"
    llm_model: str = "qwen3.5:4b"
    llm_model_critic: str | None = None
    # Qwen3-family models "think" before answering. Through ADK/LiteLLM the reasoning can
    # swallow the answer (empty content), so thinking is OFF by default for all agents.
    llm_think: bool = False
    embedding_model: str = "qwen3-embedding:0.6b"

    # Persistence
    session_db_url: str | None = None  # None/"" => in-memory sessions
    chroma_path: str = "./data/chroma"

    # Workflow
    max_critique_iterations: int = 3

    # Retrieval (hybrid search + rerank)
    retrieval_top_k: int = 4            # chunks returned to the draft agent
    retrieval_dense_k: int = 20         # candidates per dense ranker
    retrieval_keyword_k: int = 20       # candidates per keyword (BM25) ranker
    retrieval_rrf_k: int = 60           # RRF damping constant
    retrieval_query_weight: float = 1.5  # ranker weight for the adviser's query vs the notes
    retrieval_max_per_doc: int = 2      # diversity: max chunks from one template document
    rerank_mode: str = "llm"            # "llm" | "none"
    rerank_model: str | None = None     # defaults to llm_model
    rerank_candidates: int = 10         # how many fused candidates are sent to the reranker
    rerank_blend: float = 0.7           # weight of reranker score vs fusion score (0..1)
    rerank_timeout_s: float = 90.0

    cors_origins: str = "http://localhost:3000"


@lru_cache
def get_settings() -> Settings:
    return Settings()
