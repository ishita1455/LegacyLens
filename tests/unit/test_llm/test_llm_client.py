"""
Unit tests for analyzer.llm.client.

No real OpenRouter API key, server, or openai package call is needed.
All external calls are mocked with unittest.mock.
"""
from __future__ import annotations

import os
from unittest.mock import MagicMock, patch

import pytest

from analyzer.llm.client import LLMClient, LLMConfig, LLMConfigError, LLMError


# ---------------------------------------------------------------------------
# LLMConfig tests
# ---------------------------------------------------------------------------

class TestLLMConfig:
    def test_defaults(self):
        cfg = LLMConfig()
        assert cfg.api_key == ""
        assert "openrouter" in cfg.base_url
        assert cfg.model == "openai/gpt-4o-mini"
        assert cfg.max_tokens == 1024
        assert cfg.temperature == 0.1

    def test_is_configured_false_when_no_key(self):
        assert not LLMConfig(api_key="").is_configured

    def test_is_configured_true_when_key_set(self):
        assert LLMConfig(api_key="sk-test").is_configured

    def test_from_env_reads_api_key(self, monkeypatch):
        monkeypatch.setenv("OPENROUTER_API_KEY", "sk-env-key")
        cfg = LLMConfig.from_env()
        assert cfg.api_key == "sk-env-key"

    def test_from_env_reads_model(self, monkeypatch):
        monkeypatch.setenv("OPENROUTER_API_KEY", "k")
        monkeypatch.setenv("OPENROUTER_MODEL", "anthropic/claude-3-haiku")
        cfg = LLMConfig.from_env()
        assert cfg.model == "anthropic/claude-3-haiku"

    def test_from_env_reads_base_url(self, monkeypatch):
        monkeypatch.setenv("OPENROUTER_BASE_URL", "https://custom.example.com/v1")
        cfg = LLMConfig.from_env()
        assert cfg.base_url == "https://custom.example.com/v1"

    def test_from_env_reads_max_tokens(self, monkeypatch):
        monkeypatch.setenv("OPENROUTER_MAX_TOKENS", "512")
        cfg = LLMConfig.from_env()
        assert cfg.max_tokens == 512

    def test_from_env_reads_temperature(self, monkeypatch):
        monkeypatch.setenv("OPENROUTER_TEMPERATURE", "0.7")
        cfg = LLMConfig.from_env()
        assert abs(cfg.temperature - 0.7) < 1e-9

    def test_from_env_missing_key_gives_empty_string(self, monkeypatch):
        monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
        cfg = LLMConfig.from_env()
        assert cfg.api_key == ""


# ---------------------------------------------------------------------------
# LLMClient tests
# ---------------------------------------------------------------------------

def _make_openai_mock(response_text: str = "Test answer"):
    """Return a mock openai module with a pre-configured chat completion."""
    mock_openai = MagicMock()
    mock_response = MagicMock()
    mock_response.choices[0].message.content = response_text
    mock_openai.OpenAI.return_value.chat.completions.create.return_value = mock_response
    return mock_openai


class TestLLMClient:
    def _client(self, api_key: str = "sk-test") -> LLMClient:
        return LLMClient(LLMConfig(api_key=api_key))

    def test_raises_config_error_when_no_key(self):
        client = LLMClient(LLMConfig(api_key=""))
        with pytest.raises(LLMConfigError):
            client.complete("hello")

    def test_complete_returns_response_text(self):
        client = self._client()
        mock_openai = _make_openai_mock("This is the answer")
        with patch.dict("sys.modules", {"openai": mock_openai}):
            result = client.complete("What does foo do?")
        assert result == "This is the answer"

    def test_complete_sends_user_message(self):
        client = self._client()
        mock_openai = _make_openai_mock()
        create_fn = mock_openai.OpenAI.return_value.chat.completions.create
        with patch.dict("sys.modules", {"openai": mock_openai}):
            client.complete("my question", "")
        messages = create_fn.call_args[1]["messages"]
        assert any(m["role"] == "user" and m["content"] == "my question"
                   for m in messages)

    def test_complete_sends_system_message_when_provided(self):
        client = self._client()
        mock_openai = _make_openai_mock()
        create_fn = mock_openai.OpenAI.return_value.chat.completions.create
        with patch.dict("sys.modules", {"openai": mock_openai}):
            client.complete("question", "You are a helper")
        messages = create_fn.call_args[1]["messages"]
        assert messages[0] == {"role": "system", "content": "You are a helper"}
        assert messages[1]["role"] == "user"

    def test_complete_no_system_when_empty(self):
        client = self._client()
        mock_openai = _make_openai_mock()
        create_fn = mock_openai.OpenAI.return_value.chat.completions.create
        with patch.dict("sys.modules", {"openai": mock_openai}):
            client.complete("question")
        messages = create_fn.call_args[1]["messages"]
        assert len(messages) == 1
        assert messages[0]["role"] == "user"

    def test_complete_uses_configured_model(self):
        client = LLMClient(LLMConfig(api_key="k", model="anthropic/claude-3-haiku"))
        mock_openai = _make_openai_mock()
        create_fn = mock_openai.OpenAI.return_value.chat.completions.create
        with patch.dict("sys.modules", {"openai": mock_openai}):
            client.complete("q")
        assert create_fn.call_args[1]["model"] == "anthropic/claude-3-haiku"

    def test_complete_uses_configured_base_url(self):
        client = LLMClient(LLMConfig(api_key="k", base_url="https://custom.api.com/v1"))
        mock_openai = _make_openai_mock()
        with patch.dict("sys.modules", {"openai": mock_openai}):
            client.complete("q")
        mock_openai.OpenAI.assert_called_once()
        call_kwargs = mock_openai.OpenAI.call_args[1]
        assert call_kwargs["base_url"] == "https://custom.api.com/v1"

    def test_api_error_raises_llm_error(self):
        client = self._client()
        mock_openai = MagicMock()
        mock_openai.OpenAI.return_value.chat.completions.create.side_effect = (
            RuntimeError("connection refused")
        )
        with patch.dict("sys.modules", {"openai": mock_openai}):
            with pytest.raises(LLMError):
                client.complete("q")

    def test_api_key_not_in_llm_error_message(self):
        """The secret API key must never appear in error messages."""
        client = LLMClient(LLMConfig(api_key="super-secret-key-12345"))
        mock_openai = MagicMock()
        mock_openai.OpenAI.return_value.chat.completions.create.side_effect = (
            RuntimeError("something went wrong")
        )
        with patch.dict("sys.modules", {"openai": mock_openai}):
            with pytest.raises(LLMError) as exc_info:
                client.complete("q")
        assert "super-secret-key-12345" not in str(exc_info.value)

    def test_complete_returns_empty_string_when_content_none(self):
        client = self._client()
        mock_openai = MagicMock()
        mock_openai.OpenAI.return_value.chat.completions.create.return_value\
            .choices[0].message.content = None
        with patch.dict("sys.modules", {"openai": mock_openai}):
            result = client.complete("q")
        assert result == ""

    def test_complete_uses_max_tokens_from_config(self):
        client = LLMClient(LLMConfig(api_key="k", max_tokens=256))
        mock_openai = _make_openai_mock()
        create_fn = mock_openai.OpenAI.return_value.chat.completions.create
        with patch.dict("sys.modules", {"openai": mock_openai}):
            client.complete("q")
        assert create_fn.call_args[1]["max_tokens"] == 256
