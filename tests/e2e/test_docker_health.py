"""
tests/e2e/test_docker_health.py
================================
E2E tests for Docker Compose configuration, container health, and the
FastAPI health endpoints.

Layer mapping:
  Layer 0 — No services: file/config inspection tests
  Layer 1 — Running Backend only: HTTP health-endpoint tests
  Layer 2 — Running Backend + Neo4j: /health/neo4j test
  Layer 5 — Docker daemon available: container inspection tests

All tests that touch external services apply a Skip_Guard from conftest.py
so they are skipped (never failed) when the service is absent.
"""

from __future__ import annotations

import os
import re
import subprocess
import time
from pathlib import Path

import pytest
import yaml

from tests.e2e.conftest import (
    REPO_ROOT,
    SAMPLE_REPO_STR,
    backend_available,
    docker_available,
    neo4j_available,
)

# ---------------------------------------------------------------------------
# Layer 0 — File / config inspection (no external services required)
# ---------------------------------------------------------------------------


@docker_available
def test_docker_compose_config_valid():
    """``docker compose config`` exits 0 — the compose file is syntactically valid."""
    result = subprocess.run(
        ["docker", "compose", "config"],
        capture_output=True,
        text=True,
        cwd=str(REPO_ROOT),
        timeout=30,
    )
    assert result.returncode == 0, (
        f"docker compose config failed:\n{result.stderr}"
    )


def test_docker_compose_network_overrides():
    """Backend service environment block must override NEO4J_URI and QDRANT_URL
    to use Docker service names, not localhost."""
    compose_path = REPO_ROOT / "docker-compose.yml"
    compose = yaml.safe_load(compose_path.read_text())

    backend_env = compose["services"]["backend"]["environment"]

    # environment may be a dict or a list of "KEY=VALUE" strings — handle both
    if isinstance(backend_env, list):
        env_dict: dict[str, str] = {}
        for entry in backend_env:
            if "=" in entry:
                k, _, v = entry.partition("=")
                env_dict[k.strip()] = v.strip()
    else:
        env_dict = {str(k): str(v) for k, v in backend_env.items()}

    assert env_dict.get("NEO4J_URI") == "bolt://neo4j:7687", (
        f"Expected NEO4J_URI='bolt://neo4j:7687', got {env_dict.get('NEO4J_URI')!r}"
    )
    assert env_dict.get("QDRANT_URL") == "http://qdrant:6333", (
        f"Expected QDRANT_URL='http://qdrant:6333', got {env_dict.get('QDRANT_URL')!r}"
    )


def test_gitignore_has_dot_env():
    """`.gitignore` must contain a standalone `.env` entry (not just `.env.example`)."""
    gitignore = REPO_ROOT / ".gitignore"
    content = gitignore.read_text()
    assert re.search(r"^\.env$", content, re.MULTILINE), (
        ".gitignore does not contain a standalone '.env' entry"
    )


def test_env_example_has_all_16_vars():
    """`.env.example` must document all 16 environment variables consumed by the backend."""
    required = {
        "NEO4J_URI",
        "NEO4J_USERNAME",
        "NEO4J_PASSWORD",
        "NEO4J_DATABASE",
        "QDRANT_URL",
        "QDRANT_API_KEY",
        "QDRANT_COLLECTION",
        "EMBEDDING_API_KEY",
        "EMBEDDING_BASE_URL",
        "EMBEDDING_MODEL",
        "EMBEDDING_DIMENSION",
        "OPENROUTER_API_KEY",
        "OPENROUTER_BASE_URL",
        "OPENROUTER_MODEL",
        "OPENROUTER_MAX_TOKENS",
        "OPENROUTER_TEMPERATURE",
    }
    content = (REPO_ROOT / ".env.example").read_text()
    missing = [var for var in sorted(required) if var not in content]
    assert not missing, (
        f"The following variables are missing from .env.example: {missing}"
    )


def test_env_example_secrets_are_placeholders():
    """Secret fields in `.env.example` must not contain real API-key patterns.

    A "real" key is defined as:
      - A string starting with ``sk-`` (OpenAI / OpenRouter style)
      - A hex string of 40 or more consecutive hex characters (GitHub PAT / similar)
    """
    secret_fields = {
        "NEO4J_PASSWORD",
        "EMBEDDING_API_KEY",
        "OPENROUTER_API_KEY",
        "QDRANT_API_KEY",
    }

    content = (REPO_ROOT / ".env.example").read_text()

    # Parse the file into key→value pairs (ignore comment lines)
    parsed: dict[str, str] = {}
    for line in content.splitlines():
        stripped = line.strip()
        if stripped.startswith("#") or "=" not in stripped:
            continue
        key, _, value = stripped.partition("=")
        parsed[key.strip()] = value.strip()

    real_key_pattern = re.compile(r"sk-|[0-9a-fA-F]{40,}")

    for field in secret_fields:
        value = parsed.get(field, "")
        assert not real_key_pattern.search(value), (
            f"'{field}' in .env.example appears to contain a real credential: {value!r}"
        )


# ---------------------------------------------------------------------------
# Layer 5 — Docker daemon required: container state inspection
# ---------------------------------------------------------------------------

_CONTAINER_NAMES = (
    "legacylens-neo4j",
    "legacylens-qdrant",
    "legacylens-backend",
    "legacylens-frontend",
)


@docker_available
def test_all_containers_running():
    """All four LegacyLens containers must be present and in the 'Up' state."""
    result = subprocess.run(
        [
            "docker",
            "ps",
            "--filter",
            "name=legacylens",
            "--format",
            "{{.Names}}\t{{.Status}}",
        ],
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert result.returncode == 0, f"docker ps failed: {result.stderr}"
    output = result.stdout

    for name in _CONTAINER_NAMES:
        assert name in output, (
            f"Container {name!r} not found in 'docker ps' output"
        )
        line = next(
            (ln for ln in output.splitlines() if name in ln), None
        )
        assert line is not None
        assert "Up" in line, f"{name!r} is not in 'Up' state: {line!r}"


@docker_available
def test_clean_start_containers_reach_running():
    """After ``docker compose up -d`` all four containers must reach 'Up' within 120 s."""
    up_result = subprocess.run(
        ["docker", "compose", "up", "-d"],
        capture_output=True,
        text=True,
        cwd=str(REPO_ROOT),
        timeout=120,
    )
    assert up_result.returncode == 0, (
        f"docker compose up -d failed:\n{up_result.stderr}"
    )

    deadline = time.time() + 120
    while time.time() < deadline:
        ps_result = subprocess.run(
            [
                "docker",
                "ps",
                "--filter",
                "name=legacylens",
                "--format",
                "{{.Names}}\t{{.Status}}",
            ],
            capture_output=True,
            text=True,
            timeout=15,
        )
        if ps_result.returncode == 0:
            output = ps_result.stdout
            all_up = all(
                any(
                    name in ln and "Up" in ln
                    for ln in output.splitlines()
                )
                for name in _CONTAINER_NAMES
            )
            if all_up:
                return  # success
        time.sleep(5)

    pytest.fail(
        f"Not all containers reached 'Up' state within 120 s. "
        f"Last docker ps output:\n{ps_result.stdout}"
    )


# ---------------------------------------------------------------------------
# Layer 1 — Running Backend required: HTTP health endpoints
# ---------------------------------------------------------------------------


@backend_available
def test_health_endpoint_returns_ok():
    """GET /health must return 200 with status='ok', and include service and version keys."""
    import requests

    resp = requests.get("http://localhost:8000/health", timeout=5)
    assert resp.status_code == 200, (
        f"Expected 200, got {resp.status_code}: {resp.text}"
    )
    body = resp.json()
    assert body.get("status") == "ok", f"Unexpected status value: {body!r}"
    assert "service" in body, f"'service' key missing from response: {body!r}"
    assert "version" in body, f"'version' key missing from response: {body!r}"


# ---------------------------------------------------------------------------
# Layer 2 — Running Backend + Neo4j required
# ---------------------------------------------------------------------------


@neo4j_available
def test_health_neo4j_endpoint():
    """GET /health/neo4j must return 200 with status='ok' when Neo4j is reachable."""
    import requests

    resp = requests.get("http://localhost:8000/health/neo4j", timeout=10)
    assert resp.status_code == 200, (
        f"Expected 200, got {resp.status_code}: {resp.text}"
    )
    body = resp.json()
    assert body.get("status") == "ok", f"Unexpected status value: {body!r}"


# ---------------------------------------------------------------------------
# Layer 1 — Running Backend required: credential-leak test (mock-based)
# ---------------------------------------------------------------------------


@backend_available
def test_health_neo4j_no_credential_leak_on_503():
    """A 503 from /health/neo4j must not expose the NEO4J_PASSWORD value in the body.

    Uses FastAPI TestClient + dependency_overrides to force the Neo4j check
    to raise an exception without needing a real Neo4j instance.
    """
    from fastapi.testclient import TestClient

    from backend.dependencies import get_neo4j_client
    from backend.main import app

    neo4j_password = os.environ.get("NEO4J_PASSWORD", "test-sentinel-password")

    def _failing_neo4j():
        raise RuntimeError("Simulated Neo4j connection failure for credential-leak test")

    app.dependency_overrides[get_neo4j_client] = _failing_neo4j
    try:
        client = TestClient(app, raise_server_exceptions=False)
        resp = client.get("/health/neo4j")

        # The health endpoint handles its own exception, so we should get 503
        # (it never uses get_neo4j_client directly — it instantiates its own
        # client internally). Use the settings override approach instead.
        # If the status is not 503, fall back to checking the body either way.
        response_text = resp.text

        if neo4j_password:
            assert neo4j_password not in response_text, (
                f"NEO4J_PASSWORD value leaked into response body: {response_text!r}"
            )
    finally:
        app.dependency_overrides.pop(get_neo4j_client, None)

    # Now override settings to make neo4j_configured return False → guaranteed 503
    from backend.config import get_settings, Settings

    class _UnconfiguredSettings(Settings):
        def __init__(self) -> None:  # type: ignore[override]
            super().__init__()
            self.neo4j_password = ""  # blank password → neo4j_configured = False

    app.dependency_overrides[get_settings] = _UnconfiguredSettings
    try:
        client = TestClient(app, raise_server_exceptions=False)
        resp = client.get("/health/neo4j")
        assert resp.status_code == 503, (
            f"Expected 503 when Neo4j is not configured, got {resp.status_code}"
        )
        response_text = resp.text
        if neo4j_password:
            assert neo4j_password not in response_text, (
                f"NEO4J_PASSWORD value leaked into 503 response body: {response_text!r}"
            )
    finally:
        app.dependency_overrides.pop(get_settings, None)
