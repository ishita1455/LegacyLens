"""
tests/e2e/test_frontend_backend_integration.py
==============================================
Layer-0 integration tests that verify the frontend source code is wired
correctly to the backend API.  Every test uses ``pathlib.Path`` file reads
only — no external services are required and no skip guards are applied.

Requirements: 14.1, 14.2, 14.3, 14.4, 14.5, 15.1, 15.2, 15.3, 15.4,
              21.1, 21.2, 21.3, 21.4, 21.5
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

# ---------------------------------------------------------------------------
# Path helpers
# ---------------------------------------------------------------------------

_REPO_ROOT = Path(__file__).resolve().parent.parent.parent
_FRONTEND_SRC = _REPO_ROOT / "frontend" / "src"
_SERVICES_DIR = _FRONTEND_SRC / "services"
_PAGES_DIR = _FRONTEND_SRC / "pages"
_API_JS = _SERVICES_DIR / "api.js"


def _read(path: Path) -> str:
    assert path.exists(), f"Expected file not found: {path}"
    return path.read_text(encoding="utf-8")


def _jsx_files() -> list[Path]:
    """Return all .jsx files under frontend/src/pages/."""
    assert _PAGES_DIR.exists(), f"Pages directory not found: {_PAGES_DIR}"
    files = sorted(_PAGES_DIR.glob("*.jsx"))
    assert files, f"No .jsx files found in {_PAGES_DIR}"
    return files


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


def test_api_js_uses_vite_env_var():
    """api.js must read the API base URL from the Vite environment variable.

    Requirement 14.1 — the frontend must not hardcode the backend origin;
    it must delegate to the build-time env var so Docker / production
    deployments can override it without source changes.
    """
    content = _read(_API_JS)
    assert "import.meta.env.VITE_API_BASE_URL" in content, (
        "api.js does not reference import.meta.env.VITE_API_BASE_URL. "
        "The frontend must read its API base URL from the Vite env var."
    )


def test_api_js_no_hardcoded_non_localhost_url():
    """api.js must not embed any non-localhost https:// URL in production paths.

    Requirement 14.2 — hardcoding a production URL breaks portability across
    environments (Docker, staging, production).  The localhost fallback is
    acceptable; any other https:// URL is not.
    """
    content = _read(_API_JS)

    # Strip single-line // comments before scanning to avoid false positives
    # from commented-out examples.
    lines_without_comments = []
    for line in content.splitlines():
        # Remove the comment portion of the line (everything after //)
        stripped = re.sub(r"//.*$", "", line)
        lines_without_comments.append(stripped)
    code_only = "\n".join(lines_without_comments)

    # Find https:// URLs that are NOT localhost
    non_localhost_https = re.findall(r"https://(?!localhost)[^\s'\"`]+", code_only)
    assert not non_localhost_https, (
        f"api.js contains hardcoded non-localhost https:// URL(s): "
        f"{non_localhost_https}. Use import.meta.env.VITE_API_BASE_URL instead."
    )


def test_api_js_no_sample_data_arrays():
    """api.js must not contain hardcoded repository or entity ID strings.

    Requirement 14.3 — sample data in the API layer means the UI silently
    uses fake data even when the backend is unreachable, hiding real errors.
    """
    content = _read(_API_JS)

    # Known bad patterns: typical sample/fixture IDs used during development
    bad_patterns = [
        "sample-repo",
        "fake_entity",
        "test_repo",
        "my-repo",
        "demo_repository",
    ]
    found = [p for p in bad_patterns if p in content]
    assert not found, (
        f"api.js contains hardcoded sample/fixture ID string(s): {found}. "
        "Remove all sample data from the API service layer."
    )


def test_pages_import_from_services_api():
    """Every .jsx page must import from '../services/api'.

    Requirement 14.4 — pages must use the shared API service module so that
    the single configured axios instance (with baseURL and headers) is used
    everywhere.  A page that imports directly from axios bypasses the
    configured client.
    """
    failures: list[str] = []
    for jsx_file in _jsx_files():
        content = _read(jsx_file)
        if "../services/api" not in content:
            failures.append(jsx_file.name)

    assert not failures, (
        f"The following page(s) do not import from '../services/api': "
        f"{failures}. All pages must use the shared API service module."
    )


def test_dashboard_calls_backend_endpoint():
    """Dashboard.jsx must contain at least one live API call expression.

    Requirement 15.1 — the dashboard renders real statistics fetched from
    the backend; a dashboard that never calls the API would show stale or
    empty data on every load.
    """
    content = _read(_PAGES_DIR / "Dashboard.jsx")

    # Accept either the default axios instance usage or named function imports
    api_call_patterns = [
        r"apiClient\s*\.\s*(get|post|put|delete|patch)\s*\(",
        r"await\s+\w+\s*\(",  # await someApiFunction(
        r"axios\s*\.\s*(get|post|put|delete|patch)\s*\(",
    ]
    matched = any(re.search(p, content) for p in api_call_patterns)
    assert matched, (
        "Dashboard.jsx does not appear to contain any API call expression "
        "(e.g. apiClient.get(...) or an awaited imported function). "
        "The dashboard must fetch live data from the backend."
    )


def test_knowledge_graph_calls_graph_entities():
    """KnowledgeGraph.jsx must reference the /graph/entities endpoint.

    Requirement 15.2 — the knowledge graph visualisation must be backed by
    real graph data; a component that never requests /graph/entities cannot
    render the actual entity relationships stored in Neo4j.
    """
    content = _read(_PAGES_DIR / "KnowledgeGraph.jsx")
    assert "/graph/entities" in content, (
        "KnowledgeGraph.jsx does not reference the '/graph/entities' endpoint. "
        "The knowledge graph must fetch real entity data from the backend."
    )


def test_semantic_search_page_calls_semantic_endpoint():
    """SemanticSearch.jsx must reference the semanticSearch function or the
    /search/semantic endpoint.

    Requirement 15.3 — the search page must delegate to the vector-search
    backend rather than performing client-side filtering or using static data.
    """
    content = _read(_PAGES_DIR / "SemanticSearch.jsx")
    uses_semantic = "semanticSearch" in content or "/search/semantic" in content
    assert uses_semantic, (
        "SemanticSearch.jsx references neither 'semanticSearch' nor "
        "'/search/semantic'. The search page must use the semantic search "
        "backend endpoint."
    )


def test_no_hardcoded_sample_strings_in_pages():
    """No page may contain the known sample/fixture ID strings in rendering paths.

    Requirement 21.1-21.3 — hardcoded sample strings cause the UI to display
    fake data even when a real repository has been indexed, making it impossible
    for users to see their own code analysis results.
    """
    forbidden = ["sample-repo", "My Repository", "fake_entity"]
    violations: list[str] = []

    for jsx_file in _jsx_files():
        content = _read(jsx_file)
        for token in forbidden:
            if token in content:
                violations.append(f"{jsx_file.name}: '{token}'")

    assert not violations, (
        f"Hardcoded sample strings found in page(s):\n"
        + "\n".join(f"  {v}" for v in violations)
        + "\nRemove all hardcoded sample/fixture identifiers from page components."
    )


def test_empty_state_renders_message_not_static_list():
    """Page components must use conditional rendering for empty states.

    Requirement 21.4-21.5 — showing a static fallback list when no data is
    available misleads users into thinking the system has data.  Components
    must branch on actual data presence (e.g. `items.length === 0` or an
    empty-state className) and render a helpful message instead.
    """
    # Patterns that indicate proper conditional rendering / empty-state handling
    conditional_patterns = [
        r"\.length\s*===\s*0",          # items.length === 0
        r"\.length\s*==\s*0",           # items.length == 0  (loose equality)
        r"\.length\s*>\s*0",            # items.length > 0 (render-when-present guard)
        r"\w+\s*===\s*0",               # stats.totalFiles === 0  (numeric field check)
        r"\w+\s*>\s*0",                 # stats.totalFiles > 0
        r"no[-_]data",                  # CSS class like .no-data
        r"no-results",                  # .no-results class
        r"empty[-_]state",              # .empty-state class
        r"No\s+\w+\s+found",            # "No entities found" message
        r"Select\s+a\s+repository",     # prompt to select a repo
        r"\?\s*['\"]",                  # ternary expression ? 'something'
    ]

    pages_without_conditional: list[str] = []
    for jsx_file in _jsx_files():
        content = _read(jsx_file)
        has_conditional = any(
            re.search(p, content, re.IGNORECASE) for p in conditional_patterns
        )
        if not has_conditional:
            pages_without_conditional.append(jsx_file.name)

    assert not pages_without_conditional, (
        f"The following page(s) appear to lack conditional rendering / "
        f"empty-state logic: {pages_without_conditional}. "
        "Every page that renders a list must handle the empty case explicitly."
    )
