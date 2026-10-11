"""Pydantic schemas for Git repository operations."""

from __future__ import annotations

import re
from typing import Optional

from pydantic import BaseModel, Field, field_validator


class GitHubCloneRequest(BaseModel):
    """Request body for cloning a GitHub repository."""

    github_url: str = Field(
        ...,
        description="GitHub repository URL (HTTPS or SSH format)",
    )
    destination_path: str = Field(
        ...,
        description="Local destination path (must be under C:/projects/)",
    )
    repository_id: Optional[str] = Field(
        None,
        description="Repository ID (auto-generated from URL if not provided)",
    )
    branch: Optional[str] = Field(
        None,
        description="Branch to clone (defaults to default branch)",
    )

    @field_validator("github_url")
    @classmethod
    def validate_github_url(cls, v: str) -> str:
        """Validate GitHub URL format.

        Accepts:
        - HTTPS: https://github.com/user/repo or https://github.com/user/repo.git
        - SSH: git@github.com:user/repo.git

        Args:
            v: The GitHub URL to validate

        Returns:
            The validated URL

        Raises:
            ValueError: If the URL format is invalid
        """
        https_pattern = r"^https://github\.com/[\w\-]+/[\w\-\.]+(?:\.git)?$"
        ssh_pattern = r"^git@github\.com:[\w\-]+/[\w\-\.]+\.git$"

        if not (re.match(https_pattern, v) or re.match(ssh_pattern, v)):
            raise ValueError(
                "Invalid GitHub URL. Use format: https://github.com/user/repo "
                "or git@github.com:user/repo.git"
            )
        return v

    @field_validator("destination_path")
    @classmethod
    def validate_destination_path(cls, v: str) -> str:
        """Validate destination path is within allowed directory.

        Args:
            v: The destination path to validate

        Returns:
            The validated path

        Raises:
            ValueError: If the path is not within C:/projects/
        """
        normalized = v.replace("\\", "/").lower()
        if not normalized.startswith("c:/projects/"):
            raise ValueError("Destination path must be within C:/projects/ directory")
        return v


class CloneResponse(BaseModel):
    """Response returned after successfully cloning a repository."""

    message: str = Field(..., description="Success message")
    repository_id: str = Field(..., description="Repository identifier")
    local_path: str = Field(..., description="Local path where repository was cloned")
    files_found: Optional[int] = Field(
        None,
        description="Number of files found in the cloned repository",
    )
    indexing_triggered: bool = Field(
        False,
        description="Whether automatic indexing was triggered",
    )


class CloneError(BaseModel):
    """Error response for clone operation failures."""

    error_type: str = Field(
        ...,
        description=(
            "Type of error: 'network', 'authentication', 'invalid_url', "
            "'path_exists', 'git_error', 'invalid_path', 'not_found', 'branch_not_found'"
        ),
    )
    detail: str = Field(..., description="Detailed error message")
    suggestion: Optional[str] = Field(
        None,
        description="Suggestion for resolving the error",
    )
