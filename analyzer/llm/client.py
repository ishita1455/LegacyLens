"""
OpenRouter-compatible LLM client for LegacyLens.

Uses the openai SDK in OpenAI-compatible mode pointing to OpenRouter.
All configuration comes from environment variables — no secrets hardcoded.

The openai import is done lazily inside complete() so the module can be
imported and unit-tested without openai being installed or configured.

Environment variables
---------------------
OPENROUTER_API_KEY      Required.  OpenRouter API key.
OPENROUTER_BASE_URL     Base URL (default: https://openrouter.ai/api/v1).
OPENROUTER_MODEL        Model name (default: openai/gpt-4o-mini).
OPENROUTER_MAX_TOKENS   Max tokens per response (default: 1024).
OPENROUTER_TEMPERATURE  Sampling temperature (default: 0.1).
"""
from __future__ import annotations

import logging
import os
from dataclasses import dataclass

logger = logging.getLogger(__name__)

_DEFAULT_BASE_URL = "https://openrouter.ai/api/v1"
_DEFAULT_MODEL = "openai/gpt-4o-mini"
_DEFAULT_MAX_TOKENS = 1024
_DEFAULT_TEMPERATURE = 0.1
_DEFAULT_TIMEOUT = 60.0


class LLMConfigError(Exception):
    """Raised when the LLM client is improperly configured (e.g. missing key)."""


class LLMError(Exception):
    """Raised when an LLM API call fails."""


@dataclass
class LLMConfig:
    """Configuration for the OpenRouter LLM client.

    Build with :meth:`from_env` in production; pass values directly in tests.
    """

    api_key: str = ""
    base_url: str = _DEFAULT_BASE_URL
    model: str = _DEFAULT_MODEL
    max_tokens: int = _DEFAULT_MAX_TOKENS
    temperature: float = _DEFAULT_TEMPERATURE
    timeout: float = _DEFAULT_TIMEOUT

    @classmethod
    def from_env(cls) -> "LLMConfig":
        """Construct config from environment variables."""
        return cls(
            api_key=os.environ.get("OPENROUTER_API_KEY", ""),
            base_url=os.environ.get("OPENROUTER_BASE_URL", _DEFAULT_BASE_URL),
            model=os.environ.get("OPENROUTER_MODEL", _DEFAULT_MODEL),
            max_tokens=int(os.environ.get("OPENROUTER_MAX_TOKENS", str(_DEFAULT_MAX_TOKENS))),
            temperature=float(
                os.environ.get("OPENROUTER_TEMPERATURE", str(_DEFAULT_TEMPERATURE))
            ),
            timeout=float(os.environ.get("OPENROUTER_TIMEOUT", str(_DEFAULT_TIMEOUT))),
        )

    @property
    def is_configured(self) -> bool:
        """Return True when the API key is non-empty."""
        return bool(self.api_key)


class LLMClient:
    """OpenAI-compatible LLM client targeting OpenRouter.

    Parameters
    ----------
    config:
        :class:`LLMConfig` with API key and model settings.

    Raises
    ------
    LLMConfigError
        When :meth:`complete` is called without an API key.
    LLMError
        When the API call fails for any reason.
    """

    def __init__(self, config: LLMConfig) -> None:
        self._config = config

    def complete(self, user_prompt: str, system_prompt: str = "") -> str:
        """Send a completion request and return the response text.

        Parameters
        ----------
        user_prompt:
            The user-turn message (question + evidence).
        system_prompt:
            Optional system-turn message (role description).

        Returns
        -------
        str
            LLM response text.

        Raises
        ------
        LLMConfigError
            If the API key is not configured.
        LLMError
            If the API call fails.
        """
        if not self._config.is_configured:
            raise LLMConfigError(
                "OpenRouter API key is not configured. Set OPENROUTER_API_KEY."
            )

        # Lazy import so tests can mock openai without the real package
        try:
            import openai  # noqa: PLC0415
        except ImportError as exc:
            raise LLMError("openai package is not installed.") from exc

        messages = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": user_prompt})

        try:
            client = openai.OpenAI(
                api_key=self._config.api_key,
                base_url=self._config.base_url,
                timeout=self._config.timeout,
            )
            response = client.chat.completions.create(
                model=self._config.model,
                messages=messages,
                max_tokens=self._config.max_tokens,
                temperature=self._config.temperature,
            )
            text: str = response.choices[0].message.content or ""
            logger.debug(
                "LLM response: %d chars, model=%s", len(text), self._config.model
            )
            return text
        except LLMConfigError:
            raise
        except Exception as exc:
            # Never include api_key in the error message
            raise LLMError(
                f"LLM API call failed: {type(exc).__name__}: {exc}"
            ) from exc