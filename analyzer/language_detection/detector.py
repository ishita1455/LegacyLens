"""
Language detection based on file extension.

Extend ``EXTENSION_MAP`` to support additional languages in later phases.
"""

from pathlib import Path

# Maps lowercase extension (without dot) -> language label.
EXTENSION_MAP: dict[str, str] = {
    "py": "python",
    "java": "java",
    "js": "javascript",
    "jsx": "javascript",
    "ts": "typescript",
    "tsx": "typescript",
}


def detect_language(path: Path) -> str:
    """Return the language label for *path* based on its extension.

    Parameters
    ----------
    path:
        Any path object; only the suffix is used.

    Returns
    -------
    str
        ``"python"``, ``"java"``, ``"javascript"``, ``"typescript"``, or ``"other"``.
    """
    ext = path.suffix.lstrip(".").lower()
    return EXTENSION_MAP.get(ext, "other")
