"""
Unit tests for analyzer/embeddings/client.py.

All OpenAI API calls are mocked — no real API key required.
"""

from __future__ import annotations

import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

HERE = Path(__file__).resolve()
ROOT = HERE.parent.parent.parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from analyzer.embeddings.client import (
    EmbeddingClient,
    EmbeddingConfig,
    EmbeddingError,
    _DEFAULT_DIMENSION,
    _DEFAULT_MODEL,
)


# ---------------------------------------------------------------------------
# EmbeddingConfig
# ---------------------------------------------------------------------------

class TestEmbeddingConfig:
    def test_from_env_reads_api_key(self, monkeypatch):
        monkeypatch.setenv("EMBEDDING_API_KEY", "sk-test")
        monkeypatch.setenv("EMBEDDING_BASE_URL", "https://openrouter.ai/api/v1")
        monkeypatch.setenv("EMBEDDING_MODEL", "text-embedding-ada-002")
        monkeypatch.setenv("EMBEDDING_DIMENSION", "1024")
        cfg = EmbeddingConfig.from_env()
        assert cfg.api_key == "sk-test"
        assert cfg.base_url == "https://openrouter.ai/api/v1"
        assert cfg.model == "text-embedding-ada-002"
        assert cfg.dimension == 1024

    def test_from_env_defaults(self, monkeypatch):
        monkeypatch.setenv("EMBEDDING_API_KEY", "sk-x")
        monkeypatch.delenv("EMBEDDING_MODEL", raising=False)
        monkeypatch.delenv("EMBEDDING_DIMENSION", raising=False)
        cfg = EmbeddingConfig.from_env()
        assert cfg.model == _DEFAULT_MODEL
        assert cfg.dimension == _DEFAULT_DIMENSION

    def test_from_env_missing_key_raises(self, monkeypatch):
        monkeypatch.delenv("EMBEDDING_API_KEY", raising=False)
        with pytest.raises(EmbeddingError, match="EMBEDDING_API_KEY"):
            EmbeddingConfig.from_env()

    def test_configured_true_when_key_set(self):
        cfg = EmbeddingConfig(api_key="sk-test")
        assert cfg.configured is True

    def test_configured_false_when_key_empty(self):
        cfg = EmbeddingConfig(api_key="")
        assert cfg.configured is False


# ---------------------------------------------------------------------------
# EmbeddingClient
# ---------------------------------------------------------------------------

def _make_mock_openai_response(vectors):
    """Build a minimal mock of the openai embeddings response."""
    response = MagicMock()
    response.data = [
        MagicMock(embedding=v) for v in vectors
    ]
    return response


def _make_client(api_key="sk-test", model="text-embedding-3-small"):
    cfg = EmbeddingConfig(api_key=api_key, model=model, dimension=1536)
    return EmbeddingClient(cfg)


class TestEmbeddingClient:
    def test_embed_single_text(self):
        client = _make_client()
        mock_response = _make_mock_openai_response([[0.1, 0.2, 0.3]])
        mock_openai = MagicMock()
        mock_openai.embeddings.create.return_value = mock_response
        client._client = mock_openai

        result = client.embed("hello world")
        assert result == [0.1, 0.2, 0.3]

    def test_embed_calls_create_with_correct_params(self):
        client = _make_client(model="text-embedding-3-small")
        mock_response = _make_mock_openai_response([[0.1]])
        mock_openai = MagicMock()
        mock_openai.embeddings.create.return_value = mock_response
        client._client = mock_openai

        client.embed("test text")
        mock_openai.embeddings.create.assert_called_once_with(
            input=["test text"],
            model="text-embedding-3-small",
        )

    def test_embed_batch_returns_list_of_vectors(self):
        client = _make_client()
        vectors = [[0.1, 0.2], [0.3, 0.4], [0.5, 0.6]]
        mock_response = _make_mock_openai_response(vectors)
        mock_openai = MagicMock()
        mock_openai.embeddings.create.return_value = mock_response
        client._client = mock_openai

        result = client.embed_batch(["a", "b", "c"])
        assert result == vectors

    def test_embed_batch_empty_returns_empty(self):
        client = _make_client()
        result = client.embed_batch([])
        assert result == []

    def test_embed_batch_replaces_empty_strings(self):
        """Empty strings must be replaced with a space before API call."""
        client = _make_client()
        mock_response = _make_mock_openai_response([[0.0]])
        mock_openai = MagicMock()
        mock_openai.embeddings.create.return_value = mock_response
        client._client = mock_openai

        client.embed_batch([""])
        call_args = mock_openai.embeddings.create.call_args
        sent_texts = call_args[1]["input"]
        assert sent_texts == [" "]

    def test_embed_batch_in_batches_of_batch_size(self):
        """When more texts than batch_size, multiple API calls are made."""
        cfg = EmbeddingConfig(api_key="sk-test", batch_size=2)
        client = EmbeddingClient(cfg)

        mock_openai = MagicMock()
        mock_openai.embeddings.create.side_effect = [
            _make_mock_openai_response([[0.1], [0.2]]),
            _make_mock_openai_response([[0.3]]),
        ]
        client._client = mock_openai

        result = client.embed_batch(["a", "b", "c"])
        assert mock_openai.embeddings.create.call_count == 2
        assert len(result) == 3

    def test_embed_api_failure_raises_embedding_error(self):
        client = _make_client()
        mock_openai = MagicMock()
        mock_openai.embeddings.create.side_effect = RuntimeError("API timeout")
        client._client = mock_openai

        with pytest.raises(EmbeddingError, match="API timeout"):
            client.embed("test")

    def test_embed_lazy_imports_openai(self):
        """EmbeddingClient should NOT import openai at module-level."""
        client = _make_client()
        assert client._client is None  # not yet created

    def test_get_client_raises_when_openai_missing(self):
        """When openai is not installed, raise EmbeddingError with helpful msg."""
        client = _make_client()
        with patch.dict("sys.modules", {"openai": None}):
            with pytest.raises(EmbeddingError, match="openai"):
                client._get_client()

    def test_client_cached_after_first_call(self):
        """Calling embed() twice should not create the openai client twice."""
        client = _make_client()
        mock_response = _make_mock_openai_response([[0.1]])
        mock_oa = MagicMock()
        mock_oa.embeddings.create.return_value = mock_response
        client._client = mock_oa

        client.embed("a")
        client.embed("b")
        # The same mock_oa object should have been used both times
        assert client._client is mock_oa


# ---------------------------------------------------------------------------
# EmbeddingError
# ---------------------------------------------------------------------------

class TestEmbeddingError:
    def test_is_runtime_error(self):
        err = EmbeddingError("test")
        assert isinstance(err, RuntimeError)

    def test_message_preserved(self):
        err = EmbeddingError("something went wrong")
        assert "something went wrong" in str(err)
