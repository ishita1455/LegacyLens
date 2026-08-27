"""
Embedding client.

Uses the ``openai`` SDK in OpenAI-compatible mode so that any provider
that follows the OpenAI REST spec — OpenRouter, Azure OpenAI, Ollama,
local llama.cpp servers — works by changing only the base URL and API key.

Environment variables
---------------------
EMBEDDING_API_KEY     Required.  API key for the embedding service.
EMBEDDING_BASE_URL    Base URL of the OpenAI-compatible API.
                      Defaults to OpenAI's endpoint.
EMBEDDING_MODEL       Embedding model name.
                      Defaults to ``text-embedding-3-small``.
EMBEDDING_DIMENSION   Expected vector dimension.
                      Defaults to ``1536`` (text-embedding-3-small).

All values are read from the environment; nothing is ever hard-coded.
"""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from typing import List, Optional

logger = logging.getLogger(__name__)

# Default values — all overridable via env vars
_DEFAULT_BASE_URL = "https://api.openai.com/v1"
_DEFAULT_MODEL = "text-embedding-3-small"
_DEFAULT_DIMENSION = 1536
_DEFAULT_BATCH_SIZE = 100


# ---------------------------------------------------------------------------
# Public exception
# ---------------------------------------------------------------------------


class EmbeddingError(RuntimeError):
    """Raised when embedding generation fails."""


# ---------------------------------------------------------------------------
# Configuration dataclass
# ---------------------------------------------------------------------------


@dataclass
class EmbeddingConfig:
    """Embedding service configuration.

    Build with :meth:`from_env` to read values from environment variables.
    """

    api_key: str
    base_url: str = _DEFAULT_BASE_URL
    model: str = _DEFAULT_MODEL
    dimension: int = _DEFAULT_DIMENSION
    batch_size: int = _DEFAULT_BATCH_SIZE

    @classmethod
    def from_env(cls) -> "EmbeddingConfig":
        """Construct config from environment variables.

        Raises
        ------
        EmbeddingError
            When ``EMBEDDING_API_KEY`` is not set.
        """
        api_key = os.environ.get("EMBEDDING_API_KEY", "").strip()
        if not api_key:
            raise EmbeddingError(
                "EMBEDDING_API_KEY environment variable is not set. "
                "Set it to your embedding service API key."
            )
        return cls(
            api_key=api_key,
            base_url=os.environ.get("EMBEDDING_BASE_URL", _DEFAULT_BASE_URL),
            model=os.environ.get("EMBEDDING_MODEL", _DEFAULT_MODEL),
            dimension=int(os.environ.get("EMBEDDING_DIMENSION", str(_DEFAULT_DIMENSION))),
            batch_size=int(os.environ.get("EMBEDDING_BATCH_SIZE", str(_DEFAULT_BATCH_SIZE))),
        )

    @property
    def configured(self) -> bool:
        """Return ``True`` when the API key is non-empty."""
        return bool(self.api_key)


# ---------------------------------------------------------------------------
# Client
# ---------------------------------------------------------------------------


class EmbeddingClient:
    """Generate embeddings using an OpenAI-compatible REST API.

    Parameters
    ----------
    config:
        :class:`EmbeddingConfig` instance.  Pass ``EmbeddingConfig.from_env()``
        in production; pass a mock/stub in tests.

    The underlying ``openai.OpenAI`` client is only imported at call time so
    that the module can be imported even when ``openai`` is not installed —
    unit tests can mock the client entirely.
    """

    def __init__(self, config: EmbeddingConfig) -> None:
        self._config = config
        self._client = None  # lazy-initialized

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def embed(self, text: str) -> List[float]:
        """Return the embedding vector for a single text string.

        Parameters
        ----------
        text:
            The text to embed.  Should be < 8 192 tokens for most models.

        Returns
        -------
        List[float]
            Dense float vector of length ``config.dimension``.

        Raises
        ------
        EmbeddingError
            On API failure or configuration problems.
        """
        results = self.embed_batch([text])
        return results[0]

    def embed_batch(self, texts: List[str]) -> List[List[float]]:
        """Return embedding vectors for a list of texts.

        Texts are sent in batches of at most ``config.batch_size`` to
        avoid API payload limits.

        Parameters
        ----------
        texts:
            List of strings to embed.

        Returns
        -------
        List[List[float]]
            One vector per input text, in the same order.

        Raises
        ------
        EmbeddingError
            On API failure, network error, or missing configuration.
        """
        if not texts:
            return []

        client = self._get_client()
        vectors: List[List[float]] = []

        # Process in batches
        for i in range(0, len(texts), self._config.batch_size):
            batch = texts[i : i + self._config.batch_size]
            # Replace empty strings — the API rejects them
            batch = [t if t.strip() else " " for t in batch]
            try:
                response = client.embeddings.create(
                    input=batch,
                    model=self._config.model,
                )
                batch_vectors = [item.embedding for item in response.data]
                vectors.extend(batch_vectors)
                logger.debug(
                    "Embedded %d texts (model=%s)", len(batch), self._config.model
                )
            except Exception as exc:
                raise EmbeddingError(
                    f"Embedding API call failed: {exc}"
                ) from exc

        return vectors

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _get_client(self):
        """Return the cached openai.OpenAI client, creating it if needed."""
        if self._client is None:
            try:
                from openai import OpenAI
            except ImportError as exc:
                raise EmbeddingError(
                    "The 'openai' package is required. Install it with: "
                    "pip install openai"
                ) from exc

            self._client = OpenAI(
                api_key=self._config.api_key,
                base_url=self._config.base_url,
            )
        return self._client
