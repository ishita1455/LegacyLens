"""
Embeddings client layer.

Wraps an OpenAI-compatible embedding API (OpenRouter, Azure OpenAI, etc.)
to produce vector representations of code chunks.

Public API
----------
EmbeddingClient   — generates embeddings for text strings
EmbeddingConfig   — configuration dataclass read from env vars
EmbeddingError    — raised on configuration or API failures
"""

from analyzer.embeddings.client import (
    EmbeddingClient,
    EmbeddingConfig,
    EmbeddingError,
)

__all__ = ["EmbeddingClient", "EmbeddingConfig", "EmbeddingError"]
