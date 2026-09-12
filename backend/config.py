"""
Application configuration.

All settings are read from environment variables.  Copy ``.env.example``
to ``.env`` and fill in the required values before starting the server.

No credentials are ever hard-coded here.
"""

from __future__ import annotations

import os
from functools import lru_cache


class Settings:
    """Central configuration object for the LegacyLens backend.

    Attributes are populated once at import time from ``os.environ``.
    Use :func:`get_settings` (cached) rather than instantiating directly.
    """

    # ------------------------------------------------------------------
    # Application
    # ------------------------------------------------------------------
    app_name: str = "LegacyLens API"
    app_version: str = "0.10.0"
    app_description: str = (
        "LegacyLens — AI-powered legacy codebase understanding platform. "
        "Exposes repository ingestion, code-intelligence graph queries, "
        "entity retrieval, semantic hybrid search, and LLM explanation and RAG pipeline "
        "through a clean REST API."
    )
    environment: str

    # ------------------------------------------------------------------
    # Neo4j
    # ------------------------------------------------------------------
    neo4j_uri: str
    neo4j_username: str
    neo4j_password: str
    neo4j_database: str

    # ------------------------------------------------------------------
    # Qdrant
    # ------------------------------------------------------------------
    qdrant_url: str
    qdrant_api_key: str
    qdrant_collection: str

    # ------------------------------------------------------------------
    # Embeddings
    # ------------------------------------------------------------------
    embedding_api_key: str
    embedding_base_url: str
    embedding_model: str
    embedding_dimension: int

    # ------------------------------------------------------------------
    # OpenRouter / LLM
    # ------------------------------------------------------------------
    openrouter_api_key: str
    openrouter_base_url: str
    openrouter_model: str
    openrouter_max_tokens: int
    openrouter_temperature: float

    # ------------------------------------------------------------------
    # CORS
    # ------------------------------------------------------------------
    cors_origins: list[str]

    def __init__(self) -> None:
        self.environment = os.environ.get("APP_ENV", "development")

        self.neo4j_uri = os.environ.get("NEO4J_URI", "bolt://localhost:7687")
        self.neo4j_username = os.environ.get("NEO4J_USERNAME", "neo4j")
        self.neo4j_password = os.environ.get("NEO4J_PASSWORD", "")
        self.neo4j_database = os.environ.get("NEO4J_DATABASE", "neo4j")

        self.qdrant_url = os.environ.get("QDRANT_URL", "http://localhost:6333")
        self.qdrant_api_key = os.environ.get("QDRANT_API_KEY", "")
        self.qdrant_collection = os.environ.get("QDRANT_COLLECTION", "legacylens_code")

        self.embedding_api_key = os.environ.get("EMBEDDING_API_KEY", "")
        self.embedding_base_url = os.environ.get(
            "EMBEDDING_BASE_URL", "https://api.openai.com/v1"
        )
        self.embedding_model = os.environ.get(
            "EMBEDDING_MODEL", "text-embedding-3-small"
        )
        self.embedding_dimension = int(
            os.environ.get("EMBEDDING_DIMENSION", "1536")
        )

        self.openrouter_api_key = os.environ.get("OPENROUTER_API_KEY", "")
        self.openrouter_base_url = os.environ.get(
            "OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1"
        )
        self.openrouter_model = os.environ.get(
            "OPENROUTER_MODEL", "openai/gpt-4o-mini"
        )
        self.openrouter_max_tokens = int(
            os.environ.get("OPENROUTER_MAX_TOKENS", "1024")
        )
        self.openrouter_temperature = float(
            os.environ.get("OPENROUTER_TEMPERATURE", "0.1")
        )

        # Comma-separated list of allowed CORS origins.
        # Default: allow localhost React dev server ports.
        raw_origins = os.environ.get(
            "CORS_ORIGINS",
            "http://localhost:3000,http://localhost:5173,http://localhost:8080",
        )
        self.cors_origins = [o.strip() for o in raw_origins.split(",") if o.strip()]

    @property
    def neo4j_configured(self) -> bool:
        """Return True when all required Neo4j settings are non-empty."""
        return bool(self.neo4j_uri and self.neo4j_username and self.neo4j_password)

    @property
    def qdrant_configured(self) -> bool:
        """Return True when Qdrant URL is non-empty."""
        return bool(self.qdrant_url)

    @property
    def embedding_configured(self) -> bool:
        """Return True when the embedding API key is set."""
        return bool(self.embedding_api_key)

    @property
    def semantic_search_configured(self) -> bool:
        """Return True when both Qdrant and embeddings are configured."""
        return self.qdrant_configured and self.embedding_configured

    @property
    def llm_configured(self) -> bool:
        """Return True when the OpenRouter API key is set."""
        return bool(self.openrouter_api_key)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return the application settings singleton (cached after first call)."""
    return Settings()
