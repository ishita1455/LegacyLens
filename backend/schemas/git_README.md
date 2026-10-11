# Git Schemas Documentation

This file contains Pydantic schemas for Git repository operations, specifically for cloning GitHub repositories.

## Schemas

### GitHubCloneRequest

Request body for cloning a GitHub repository.

**Fields:**
- `github_url` (str, required): GitHub repository URL in HTTPS or SSH format
  - HTTPS: `https://github.com/user/repo` or `https://github.com/user/repo.git`
  - SSH: `git@github.com:user/repo.git`
- `destination_path` (str, required): Local destination path (must be under C:/projects/)
  - Supports both forward slashes and Windows backslashes
  - Automatically normalized during validation
- `repository_id` (str, optional): Repository identifier (auto-generated from URL if not provided)
- `branch` (str, optional): Branch to clone (defaults to repository's default branch)

**Validators:**
- `validate_github_url`: Ensures URL matches GitHub HTTPS or SSH format
- `validate_destination_path`: Ensures path is within C:/projects/ directory

**Example:**
```python
from backend.schemas.git import GitHubCloneRequest

request = GitHubCloneRequest(
    github_url="https://github.com/octocat/Hello-World",
    destination_path="C:/projects/hello-world",
    repository_id="hello-world",
    branch="main"
)
```

### CloneResponse

Response returned after successfully cloning a repository.

**Fields:**
- `message` (str): Success message
- `repository_id` (str): Repository identifier
- `local_path` (str): Local path where repository was cloned
- `files_found` (int, optional): Number of files found in the cloned repository
- `indexing_triggered` (bool): Whether automatic indexing was triggered (default: False)

**Example:**
```python
from backend.schemas.git import CloneResponse

response = CloneResponse(
    message="Repository cloned successfully",
    repository_id="hello-world",
    local_path="C:/projects/hello-world",
    files_found=42,
    indexing_triggered=False
)
```

### CloneError

Error response for clone operation failures.

**Fields:**
- `error_type` (str): Type of error
  - Possible values: `network`, `authentication`, `invalid_url`, `path_exists`, `git_error`, `invalid_path`, `not_found`, `branch_not_found`
- `detail` (str): Detailed error message
- `suggestion` (str, optional): Suggestion for resolving the error

**Example:**
```python
from backend.schemas.git import CloneError

error = CloneError(
    error_type="authentication",
    detail="Authentication failed: permission denied",
    suggestion="Configure Git credentials or use SSH keys for private repositories"
)
```

## Usage in FastAPI

These schemas are designed to be used with FastAPI endpoints:

```python
from fastapi import APIRouter, HTTPException
from backend.schemas.git import GitHubCloneRequest, CloneResponse, CloneError

router = APIRouter()

@router.post("/repositories/clone", response_model=CloneResponse)
async def clone_repository(request: GitHubCloneRequest) -> CloneResponse:
    # Implementation here
    pass
```

## Validation Examples

### Valid URLs
- `https://github.com/user/repo`
- `https://github.com/user/repo.git`
- `git@github.com:user/repo.git`

### Invalid URLs (will raise ValidationError)
- `https://gitlab.com/user/repo` (not GitHub)
- `http://github.com/user/repo` (not HTTPS)
- `github.com/user/repo` (missing protocol)
- `https://github.com/user` (incomplete path)

### Valid Paths
- `C:/projects/my-repo`
- `C:\projects\my-repo` (Windows backslashes normalized to forward slashes)
- `c:/projects/my-repo` (case-insensitive validation)

### Invalid Paths (will raise ValidationError)
- `D:/projects/my-repo` (not on C: drive)
- `/home/user/projects/my-repo` (not within C:/projects/)
- `C:/other/path/repo` (not within C:/projects/)

## Testing

The schemas have been tested for:
- ✓ URL validation (HTTPS and SSH formats)
- ✓ Path validation (containment and normalization)
- ✓ Optional fields (repository_id, branch, suggestion)
- ✓ JSON serialization/deserialization
- ✓ Pydantic model_dump()
- ✓ Import from backend.schemas package
