"""
Git operations service for cloning repositories.
"""

import logging
import re
from pathlib import Path
from typing import Optional, Tuple

try:
    import git
    from git.exc import GitCommandError
    GIT_AVAILABLE = True
except (ImportError, Exception) as e:
    logging.warning(f"GitPython not available: {e}. Git cloning will be disabled.")
    GIT_AVAILABLE = False
    GitCommandError = Exception  # Fallback

logger = logging.getLogger(__name__)


class GitServiceError(Exception):
    """Base exception for Git service errors."""
    pass


class GitCloneError(GitServiceError):
    """Raised when Git clone operation fails."""
    def __init__(self, error_type: str, detail: str, suggestion: Optional[str] = None):
        self.error_type = error_type
        self.detail = detail
        self.suggestion = suggestion
        super().__init__(detail)


class GitService:
    """Service for Git repository operations."""
    
    ALLOWED_BASE_PATH = Path("C:/projects")
    
    def __init__(self):
        """Initialize Git service."""
        if not GIT_AVAILABLE:
            logger.warning("Git service initialized but git binary is not available")
    
    def _check_git_available(self):
        """Check if git is available and raise error if not."""
        if not GIT_AVAILABLE:
            raise GitCloneError(
                error_type="git_unavailable",
                detail="Git is not installed in the container",
                suggestion="Please contact the administrator to install git"
            )
    
    def extract_repo_name(self, github_url: str) -> str:
        """Extract repository name from GitHub URL."""
        url = github_url.rstrip('/')
        if url.endswith('.git'):
            url = url[:-4]
        if ':' in url and not url.startswith('https://'):
            url = url.split(':')[-1]
        return url.split('/')[-1]
    
    def generate_repository_id(self, github_url: str) -> str:
        """Generate repository ID from GitHub URL."""
        url = github_url.rstrip('/')
        if url.endswith('.git'):
            url = url[:-4]
        
        if url.startswith('https://github.com/'):
            parts = url.replace('https://github.com/', '').split('/')
        elif url.startswith('git@github.com:'):
            parts = url.replace('git@github.com:', '').split('/')
        else:
            url = url.replace('http://github.com/', '')
            url = url.replace('https://github.com/', '')
            url = url.replace('git@github.com:', '')
            parts = url.split('/')
        
        if len(parts) >= 2:
            return f"{parts[0]}-{parts[1]}"
        return parts[0] if parts else "unknown-repo"
    
    def validate_destination_path(self, destination_path: str) -> Path:
        """Validate and normalize destination path."""
        normalized_input = destination_path.replace('\\', '/')
        path = Path(normalized_input).resolve()
        allowed_base = self.ALLOWED_BASE_PATH.resolve()
        
        try:
            path.relative_to(allowed_base)
        except ValueError:
            raise GitCloneError(
                error_type="invalid_path",
                detail=f"Path must be within {self.ALLOWED_BASE_PATH}",
                suggestion="Use a path like C:/projects/my-repo"
            )
        
        if path.exists():
            raise GitCloneError(
                error_type="path_exists",
                detail=f"Directory {path} already exists",
                suggestion="Use a different destination path or delete the existing directory"
            )
        
        return path
    
    def clone_repository(
        self,
        github_url: str,
        destination_path: str,
        branch: Optional[str] = None
    ) -> Tuple[Path, int]:
        """Clone a GitHub repository."""
        self._check_git_available()
        
        dest_path = self.validate_destination_path(destination_path)
        logger.info(f"Cloning {github_url} to {dest_path}")
        
        try:
            if branch:
                repo = git.Repo.clone_from(
                    github_url,
                    dest_path,
                    branch=branch,
                    depth=1
                )
            else:
                repo = git.Repo.clone_from(
                    github_url,
                    dest_path,
                    depth=1
                )
            
            logger.info(f"Successfully cloned {github_url}")
            file_count = sum(1 for _ in dest_path.rglob('*') if _.is_file())
            return dest_path, file_count
            
        except GitCommandError as e:
            logger.error(f"Git clone failed: {e}")
            error_msg = str(e).lower()
            if 'could not resolve host' in error_msg or 'network' in error_msg:
                error_type = "network"
                detail = "Network error: Could not connect to GitHub"
                suggestion = "Check your internet connection and try again"
            elif 'authentication' in error_msg or 'permission denied' in error_msg:
                error_type = "authentication"
                detail = "Authentication failed"
                suggestion = "For private repositories, configure Git credentials or use SSH"
            elif 'repository not found' in error_msg or '404' in error_msg:
                error_type = "not_found"
                detail = f"Repository not found: {github_url}"
                suggestion = "Check the URL and verify the repository exists and is accessible"
            elif 'branch' in error_msg:
                error_type = "branch_not_found"
                detail = f"Branch '{branch}' not found"
                suggestion = "Check the branch name or omit to use the default branch"
            else:
                error_type = "git_error"
                detail = f"Git clone failed: {str(e)}"
                suggestion = None
            
            raise GitCloneError(error_type, detail, suggestion)
        
        except Exception as e:
            logger.error(f"Unexpected error during clone: {e}")
            raise GitCloneError(
                error_type="unexpected",
                detail=f"Unexpected error: {str(e)}",
                suggestion=None
            )
