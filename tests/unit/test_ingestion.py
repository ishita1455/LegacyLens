"""
Unit tests for the repository ingestion module.

Covers:
- scanning a valid repository
- Python / Java file detection
- unsupported file classification
- excluded directory pruning (.git and others)
- line count calculation
- SHA-256 generation
- invalid repository path error handling
- file-instead-of-directory error handling
"""

import hashlib
import os
import sys
from pathlib import Path

import pytest

# ---------------------------------------------------------------------------
# Make the LegacyLens source tree importable when running pytest from the
# project root or the LegacyLens/ sub-directory.
# ---------------------------------------------------------------------------

HERE = Path(__file__).resolve()
LEGACYLENS_ROOT = HERE.parent.parent.parent  # …/LegacyLens
if str(LEGACYLENS_ROOT) not in sys.path:
    sys.path.insert(0, str(LEGACYLENS_ROOT))

from analyzer.ingestion.filters import DEFAULT_IGNORED_DIRS, is_binary_file, is_excluded_dir
from analyzer.ingestion.metadata import compute_line_count, compute_sha256
from analyzer.ingestion.scanner import RepositoryScanError, scan_repository
from analyzer.language_detection.detector import detect_language

# ---------------------------------------------------------------------------
# Fixture path helpers
# ---------------------------------------------------------------------------

FIXTURE_REPO = LEGACYLENS_ROOT / "tests" / "fixtures" / "sample_repo"


# ===========================================================================
# Language detection
# ===========================================================================


def test_detect_python_file():
    assert detect_language(Path("module.py")) == "python"


def test_detect_java_file():
    assert detect_language(Path("Main.java")) == "java"


def test_detect_unsupported_file():
    assert detect_language(Path("README.md")) == "other"


def test_detect_no_extension():
    assert detect_language(Path("Makefile")) == "other"


def test_detect_case_insensitive():
    """Extension matching must be case-insensitive."""
    assert detect_language(Path("Main.JAVA")) == "java"
    assert detect_language(Path("Script.PY")) == "python"


# ===========================================================================
# Excluded directory filter
# ===========================================================================


def test_excluded_dir_git():
    assert is_excluded_dir(".git") is True


def test_excluded_dir_venv():
    assert is_excluded_dir(".venv") is True


def test_excluded_dir_pycache():
    assert is_excluded_dir("__pycache__") is True


def test_non_excluded_dir():
    assert is_excluded_dir("src") is False


def test_custom_ignored_dirs():
    """Callers can supply a custom ignored-dir set."""
    custom = frozenset({"vendor", "third_party"})
    assert is_excluded_dir("vendor", custom) is True
    assert is_excluded_dir(".git", custom) is False


# ===========================================================================
# Line count
# ===========================================================================


def test_line_count_python_fixture():
    count = compute_line_count(FIXTURE_REPO / "hello.py")
    assert count == 10


def test_line_count_java_fixture():
    count = compute_line_count(FIXTURE_REPO / "Hello.java")
    assert count == 13


def test_line_count_empty_file(tmp_path):
    empty = tmp_path / "empty.txt"
    empty.write_text("")
    assert compute_line_count(empty) == 0


def test_line_count_single_line(tmp_path):
    f = tmp_path / "one.txt"
    f.write_text("hello")
    assert compute_line_count(f) == 1


# ===========================================================================
# SHA-256
# ===========================================================================


def test_sha256_known_value(tmp_path):
    f = tmp_path / "data.txt"
    content = b"LegacyLens test"
    f.write_bytes(content)
    expected = hashlib.sha256(content).hexdigest()
    assert compute_sha256(f) == expected


def test_sha256_different_files_differ(tmp_path):
    a = tmp_path / "a.txt"
    b = tmp_path / "b.txt"
    a.write_text("file A")
    b.write_text("file B")
    assert compute_sha256(a) != compute_sha256(b)


def test_sha256_same_content_same_hash(tmp_path):
    a = tmp_path / "a.txt"
    b = tmp_path / "b.txt"
    a.write_text("identical")
    b.write_text("identical")
    assert compute_sha256(a) == compute_sha256(b)


# ===========================================================================
# scan_repository — invalid inputs
# ===========================================================================


def test_scan_nonexistent_path():
    with pytest.raises(RepositoryScanError, match="does not exist"):
        scan_repository("/nonexistent/path/that/should/never/exist")


def test_scan_file_instead_of_directory(tmp_path):
    f = tmp_path / "not_a_dir.py"
    f.write_text("x = 1")
    with pytest.raises(RepositoryScanError, match="file"):
        scan_repository(f)


# ===========================================================================
# scan_repository — valid fixture repository
# ===========================================================================


@pytest.fixture()
def manifest():
    """Scan the sample fixture repo once; reuse across tests."""
    return scan_repository(FIXTURE_REPO)


def test_manifest_repository_name(manifest):
    assert manifest.repository_name == "sample_repo"


def test_manifest_repository_root_is_absolute(manifest):
    assert Path(manifest.repository_root).is_absolute()


def test_manifest_has_python_file(manifest):
    languages = [f.language for f in manifest.supported_files]
    assert "python" in languages


def test_manifest_has_java_file(manifest):
    languages = [f.language for f in manifest.supported_files]
    assert "java" in languages


def test_manifest_has_other_file(manifest):
    """README.md should be classified as 'other'."""
    languages = [f.language for f in manifest.supported_files]
    assert "other" in languages


def test_manifest_git_dir_excluded(manifest):
    """No file from the .git directory should appear in supported_files."""
    for fm in manifest.supported_files:
        assert ".git" not in Path(fm.relative_path).parts


def test_manifest_total_files_positive(manifest):
    assert manifest.total_files > 0


def test_manifest_supported_files_have_relative_paths(manifest):
    """Relative paths must not start with the repository root."""
    root = manifest.repository_root
    for fm in manifest.supported_files:
        assert not fm.relative_path.startswith(root)


def test_manifest_supported_files_sha256_length(manifest):
    for fm in manifest.supported_files:
        assert len(fm.sha256) == 64


def test_manifest_supported_files_line_count_positive(manifest):
    for fm in manifest.supported_files:
        assert fm.line_count > 0


def test_manifest_python_file_metadata(manifest):
    py_files = [f for f in manifest.supported_files if f.language == "python"]
    assert len(py_files) >= 1
    filenames = [f.filename for f in py_files]
    assert "hello.py" in filenames
    py = next(f for f in py_files if f.filename == "hello.py")
    assert py.extension == "py"
    assert py.file_size > 0


def test_manifest_java_file_metadata(manifest):
    java_files = [f for f in manifest.supported_files if f.language == "java"]
    assert len(java_files) == 1
    java = java_files[0]
    assert java.filename == "Hello.java"
    assert java.extension == "java"


# ===========================================================================
# scan_repository — custom ignored dirs
# ===========================================================================


def test_custom_ignored_dirs_in_scan(tmp_path):
    """A directory in a custom ignored set should be pruned."""
    vendor = tmp_path / "vendor"
    vendor.mkdir()
    (vendor / "lib.py").write_text("x = 1\n")
    (tmp_path / "main.py").write_text("import vendor\n")

    manifest = scan_repository(tmp_path, ignored_dirs=frozenset({"vendor"}))
    paths = [f.relative_path for f in manifest.supported_files]
    assert not any("vendor" in p for p in paths)
    assert any("main.py" in p for p in paths)


# ===========================================================================
# Binary file detection
# ===========================================================================


def test_binary_file_excluded(tmp_path):
    """A file containing null bytes should be treated as binary and ignored."""
    binary = tmp_path / "image.bin"
    binary.write_bytes(b"\x00\x01\x02\x03binary content")
    (tmp_path / "main.py").write_text("print('hi')\n")

    manifest = scan_repository(tmp_path)
    filenames = [f.filename for f in manifest.supported_files]
    assert "image.bin" not in filenames
    assert "main.py" in filenames
