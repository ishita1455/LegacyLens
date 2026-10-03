"""
Unit tests for backend/utils/path_utils.py (extended coverage).

Tests:
- translate_to_container_path: C:\\projects\\ conversion, Unix passthrough
- is_outside_container_mount: out-of-mount detection for various path forms
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve()
ROOT = HERE.parent.parent.parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.utils.path_utils import is_outside_container_mount, translate_to_container_path


class TestTranslateToContainerPath:
    def test_cprojects_path_translates(self):
        """C:\\projects\\foo must translate to /projects/foo."""
        result = translate_to_container_path("C:\\projects\\foo")
        assert result == "/projects/foo"

    def test_unix_projects_path_passthrough(self):
        """/projects/foo is already a container path — must pass through unchanged."""
        result = translate_to_container_path("/projects/foo")
        assert result == "/projects/foo"


class TestIsOutsideContainerMount:
    def test_other_windows_path_outside_mount(self):
        """C:\\Users\\x is not under the projects mount — must return True."""
        assert is_outside_container_mount("C:\\Users\\x") is True

    def test_cprojects_not_outside_mount(self):
        """C:\\projects\\foo is under the mount — must return False."""
        assert is_outside_container_mount("C:\\projects\\foo") is False

    def test_unix_projects_not_outside_mount(self):
        """/projects/foo is the container path itself — must return False."""
        assert is_outside_container_mount("/projects/foo") is False

    def test_onedrive_path_outside_mount(self):
        """A deep OneDrive path is outside the Docker mount — must return True."""
        assert (
            is_outside_container_mount(
                "C:\\Users\\hp\\OneDrive\\Dokumen\\LegacyLens"
            )
            is True
        )
