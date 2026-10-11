# Design: GitHub Repository Auto-Clone & Index

## Architecture Overview

This feature adds GitHub repository cloning capability to LegacyLens, enabling users to analyze public and private repositories without manual file system operations. The implementation uses GitPython for Git operations and integrates with the existing FastAPI backend and React frontend.

### Component Diagram

```
┌─────────────────────────────────────────────┐
│         Frontend (React)                     │
│  ┌────────────────────────────────────────┐ │
│  │  RepositoryManager.jsx                 │ │
│  │  - Manual Path Entry                   │ │
│  │  - Repository Selection (existing)     │ │
│  │  - GitHub Clone (NEW)                  │ │
│  └────────────────────────────────────────┘ │
└──────────────────┬──────────────────────────┘
                   │ HTTP/REST
┌──────────────────▼──────────────────────────┐
│         Backend (FastAPI)                    │
│  ┌────────────────────────────────────────┐ │
│  │  routers/repositories.py               │ │
│  │  POST /repositories/clone (NEW)        │ │
│  └────────────────┬───────────────────────┘ │
│                   │                          │
│  ┌────────────────▼───────────────────────┐ │
│  │  services/git_service.py (NEW)         │ │
│  │  - validate_github_url()               │ │
│  │  - validate_destination_path()         │ │
│  │  - clone_repository()                  │ │
│  │  - check_existing_repository()         │ │
│  └────────────────┬───────────────────────┘ │
└───────────────────┼─────────────────────────┘
                    │
┌───────────────────▼─────────────────────────┐
│         File System                          │
│  C:\projects\{repo-name}\                   │
│  - Cloned repository contents               │
└─────────────────────────────────────────────┘
```

## Data Models

### Frontend Models

```typescript
interface GitHubCloneRequest {
  githubUrl: string;
  destinationPath: string;
  repositoryId?: string;  // Optional: auto-generated from URL if not provided
  branch?: string;  // Optional: defaults to 'main' or default branch
}

interface CloneProgress {
  stage: 'validating' | 'cloning' | 'indexing' | 'complete' | 'error';
  message: string;
  percentComplete: number;
}

interface CloneResponse {
  message: string;
  repositoryId: string;
  localPath: string;
  filesFound?: number;
  indexingTriggered: boolean;
}
```

### Backend Schemas

```python
# backend/schemas/git.py (NEW FILE)

from pydantic import BaseModel, Field, validator
import re

class GitHubCloneRequest(BaseModel):
    """Request to clone a GitHub repository."""
    github_url: str = Field(..., description="GitHub repository URL (HTTPS or SSH)")
    destination_path: str = Field(..., description="Local destination path (must be under C:/projects/)")
    repository_id: str | None = Field(None, description="Repository ID (auto-generated if not provided)")
    branch: str | None = Field(None, description="Branch to clone (defaults to default branch)")
    
    @validator('github_url')
    def validate_github_url(cls, v):
        """Validate GitHub URL format."""
        https_pattern = r'^https://github\.com/[\w\-]+/[\w\-\.]+(?:\.git)?$'
        ssh_pattern = r'^git@github\.com:[\w\-]+/[\w\-\.]+\.git$'
        
        if not (re.match(https_pattern, v) or re.match(ssh_pattern, v)):
            raise ValueError(
                "Invalid GitHub URL. Use format: https://github.com/user/repo "
                "or git@github.com:user/repo.git"
            )
        return v
    
    @validator('destination_path')
    def validate_destination_path(cls, v):
        """Validate destination path is within allowed directory."""
        normalized = v.replace('\\', '/').lower()
        if not normalized.startswith('c:/projects/'):
            raise ValueError(
                "Destination path must be within C:/projects/ directory"
            )
        return v


class CloneResponse(BaseModel):
    """Response after cloning a repository."""
    message: str
    repository_id: str
    local_path: str
    files_found: int | None = None
    indexing_triggered: bool = False
    
class CloneError(BaseModel):
    """Error response for clone failures."""
    error_type: str  # 'network', 'authentication', 'invalid_url', 'path_exists', 'git_error'
    detail: str
    suggestion: str | None = None
```

## API Endpoints

### POST /repositories/clone

Clone a GitHub repository and optionally trigger indexing.

**Request:**
```json
{
  "github_url": "https://github.com/user/repo",
  "destination_path": "C:/projects/my-repo",
  "repository_id": "my-repo",
  "branch": "main"
}
```

**Response (Success):**
```json
{
  "message": "Repository cloned successfully",
  "repository_id": "my-repo",
  "local_path": "C:/projects/my-repo",
  "files_found": 42,
  "indexing_triggered": false
}
```

**Response (Error):**
```json
{
  "error_type": "path_exists",
  "detail": "Directory C:/projects/my-repo already exists",
  "suggestion": "Use a different destination path or delete the existing directory"
}
```

**Status Codes:**
- 200: Successfully cloned
- 409: Repository already exists at destination
- 422: Validation error (invalid URL or path)
- 503: Git operation failed (network, authentication, etc.)

## Implementation Details

### Backend: Git Service

```python
# backend/services/git_service.py (NEW FILE)

"""
Git operations service for cloning repositories.
"""

import logging
import os
import re
from pathlib import Path
from typing import Tuple

import git  # GitPython
from git.exc import GitCommandError, InvalidGitRepositoryError

logger = logging.getLogger(__name__)


class GitServiceError(Exception):
    """Base exception for Git service errors."""
    pass


class GitCloneError(GitServiceError):
    """Raised when Git clone operation fails."""
    def __init__(self, error_type: str, detail: str, suggestion: str | None = None):
        self.error_type = error_type
        self.detail = detail
        self.suggestion = suggestion
        super().__init__(detail)


class GitService:
    """Service for Git repository operations."""
    
    ALLOWED_BASE_PATH = Path("C:/projects")
    
    def __init__(self):
        """Initialize Git service."""
        pass
    
    def extract_repo_name(self, github_url: str) -> str:
        """Extract repository name from GitHub URL.
        
        Examples:
            https://github.com/user/repo -> repo
            https://github.com/user/repo.git -> repo
            git@github.com:user/repo.git -> repo
        """
        # Remove .git suffix if present
        url = github_url.rstrip('.git')
        # Extract last segment
        return url.split('/')[-1]
    
    def generate_repository_id(self, github_url: str) -> str:
        """Generate repository ID from GitHub URL.
        
        Uses format: user-repo
        """
        if github_url.startswith('https://'):
            # https://github.com/user/repo
            parts = github_url.replace('https://github.com/', '').rstrip('.git').split('/')
        else:
            # git@github.com:user/repo.git
            parts = github_url.replace('git@github.com:', '').rstrip('.git').split('/')
        
        if len(parts) >= 2:
            return f"{parts[0]}-{parts[1]}"
        return parts[0]
    
    def validate_destination_path(self, destination_path: str) -> Path:
        """Validate and normalize destination path.
        
        Ensures path is within C:/projects/ and doesn't exist yet.
        """
        path = Path(destination_path).resolve()
        
        # Check if path is within allowed directory
        try:
            path.relative_to(self.ALLOWED_BASE_PATH)
        except ValueError:
            raise GitCloneError(
                error_type="invalid_path",
                detail=f"Path must be within {self.ALLOWED_BASE_PATH}",
                suggestion="Use a path like C:/projects/my-repo"
            )
        
        # Check if path already exists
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
        branch: str | None = None
    ) -> Tuple[Path, int]:
        """Clone a GitHub repository.
        
        Args:
            github_url: GitHub repository URL (HTTPS or SSH)
            destination_path: Local destination path
            branch: Branch to clone (optional)
        
        Returns:
            Tuple of (local_path, files_count)
        
        Raises:
            GitCloneError: If clone operation fails
        """
        # Validate destination
        dest_path = self.validate_destination_path(destination_path)
        
        logger.info(f"Cloning {github_url} to {dest_path}")
        
        try:
            # Clone repository
            if branch:
                repo = git.Repo.clone_from(
                    github_url,
                    dest_path,
                    branch=branch,
                    depth=1  # Shallow clone for faster performance
                )
            else:
                repo = git.Repo.clone_from(
                    github_url,
                    dest_path,
                    depth=1
                )
            
            logger.info(f"Successfully cloned {github_url}")
            
            # Count files
            file_count = sum(1 for _ in dest_path.rglob('*') if _.is_file())
            
            return dest_path, file_count
            
        except GitCommandError as e:
            logger.error(f"Git clone failed: {e}")
            
            # Parse error type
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
```

### Backend: Repository Router Update

```python
# backend/routers/repositories.py (UPDATE)

from backend.schemas.git import GitHubCloneRequest, CloneResponse, CloneError
from backend.services.git_service import GitService, GitCloneError

# Add to router
@router.post(
    "/clone",
    response_model=CloneResponse,
    summary="Clone GitHub repository",
    description=(
        "Clone a GitHub repository to a local path and optionally trigger indexing. "
        "Supports HTTPS and SSH URLs for public and private repositories."
    ),
    responses={
        200: {"description": "Repository cloned successfully"},
        409: {"description": "Repository already exists at destination", "model": CloneError},
        422: {"description": "Invalid URL or path", "model": CloneError},
        503: {"description": "Git operation failed", "model": CloneError},
    },
)
def clone_github_repository(
    body: GitHubCloneRequest,
    git_service: GitService = Depends(get_git_service),
    retriever: GraphRetriever = Depends(get_graph_retriever),
) -> CloneResponse:
    """Clone a GitHub repository and prepare it for indexing."""
    try:
        # Auto-generate repository ID if not provided
        repository_id = body.repository_id or git_service.generate_repository_id(body.github_url)
        
        # Clone the repository
        local_path, file_count = git_service.clone_repository(
            github_url=body.github_url,
            destination_path=body.destination_path,
            branch=body.branch
        )
        
        # Create repository node in Neo4j
        repo = retriever.get_repository(repository_id)
        if repo is None:
            client = retriever._client
            create_query = """
            MERGE (r:Repository {id: $repository_id})
            SET r.name = $name,
                r.github_url = $github_url,
                r.local_path = $local_path
            RETURN r
            """
            client.execute_query(create_query, {
                "repository_id": repository_id,
                "name": git_service.extract_repo_name(body.github_url),
                "github_url": body.github_url,
                "local_path": str(local_path),
            })
        
        logger.info(f"Repository '{repository_id}' cloned successfully to {local_path}")
        
        return CloneResponse(
            message="Repository cloned successfully",
            repository_id=repository_id,
            local_path=str(local_path),
            files_found=file_count,
            indexing_triggered=False
        )
        
    except GitCloneError as e:
        if e.error_type == "path_exists":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail={"error_type": e.error_type, "detail": e.detail, "suggestion": e.suggestion}
            )
        elif e.error_type in ("network", "authentication", "git_error"):
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail={"error_type": e.error_type, "detail": e.detail, "suggestion": e.suggestion}
            )
        else:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail={"error_type": e.error_type, "detail": e.detail, "suggestion": e.suggestion}
            )
    except Exception as e:
        logger.error(f"Unexpected error in clone_github_repository: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="An unexpected error occurred during cloning"
        )


# Add dependency injection
def get_git_service() -> GitService:
    """Dependency injection for GitService."""
    return GitService()
```

### Frontend: API Service Update

```javascript
// frontend/src/services/api.js (UPDATE)

export const cloneGitHubRepository = async (githubUrl, destinationPath, repositoryId = null, branch = null) => {
  const response = await apiClient.post('/repositories/clone', {
    github_url: githubUrl,
    destination_path: destinationPath,
    repository_id: repositoryId,
    branch: branch,
  });
  return response.data;
};
```

### Frontend: Repository Manager Update

```javascript
// frontend/src/pages/RepositoryManager.jsx (UPDATE)

import { useState } from 'react';
import { FiUpload, FiFolder, FiCheckCircle, FiX, FiDownload, FiGithub } from 'react-icons/fi';
import { indexRepository, getIndexingStatus, cloneGitHubRepository } from '../services/api';
import './RepositoryManager.css';

const RepositoryManager = () => {
  // Existing state
  const [repositoryPath, setRepositoryPath] = useState('');
  const [repositoryId, setRepositoryId] = useState('');
  const [isIndexing, setIsIndexing] = useState(false);
  const [indexingResult, setIndexingResult] = useState(null);
  const [error, setError] = useState(null);
  
  // NEW: Clone-specific state
  const [activeTab, setActiveTab] = useState('manual'); // 'manual' | 'github'
  const [githubUrl, setGithubUrl] = useState('');
  const [cloneDestination, setCloneDestination] = useState('');
  const [cloneBranch, setCloneBranch] = useState('');
  const [isCloning, setIsCloning] = useState(false);
  const [cloneResult, setCloneResult] = useState(null);

  // Existing handleIndex function...

  // NEW: Handle GitHub clone
  const handleClone = async () => {
    if (!githubUrl || !cloneDestination) {
      setError('Please provide both GitHub URL and destination path');
      return;
    }

    setIsCloning(true);
    setError(null);
    setCloneResult(null);

    try {
      const result = await cloneGitHubRepository(
        githubUrl,
        cloneDestination,
        repositoryId || null,
        cloneBranch || null
      );
      setCloneResult(result);
      
      // Optionally trigger indexing after successful clone
      if (window.confirm('Repository cloned successfully. Would you like to index it now?')) {
        setRepositoryPath(result.local_path);
        setRepositoryId(result.repository_id);
        setActiveTab('manual');
        // Call existing handleIndex
        await handleIndex();
      }
    } catch (err) {
      const errorData = err.response?.data;
      if (errorData && errorData.detail) {
        const detail = errorData.detail;
        let errorMessage = detail.detail || detail;
        if (detail.suggestion) {
          errorMessage += `\n\nSuggestion: ${detail.suggestion}`;
        }
        setError(errorMessage);
      } else {
        setError('Failed to clone repository');
      }
    } finally {
      setIsCloning(false);
    }
  };

  // Existing handleCheckStatus...
  // Existing downloadCSV...

  return (
    <div className="repository-manager">
      <h1 className="page-title">Repository Manager</h1>

      {/* NEW: Tab selector */}
      <div className="tab-selector">
        <button 
          className={`tab-button ${activeTab === 'manual' ? 'active' : ''}`}
          onClick={() => setActiveTab('manual')}
        >
          <FiFolder size={16} />
          Manual Path
        </button>
        <button 
          className={`tab-button ${activeTab === 'github' ? 'active' : ''}`}
          onClick={() => setActiveTab('github')}
        >
          <FiGithub size={16} />
          Clone from GitHub
        </button>
      </div>

      {/* Existing manual upload section - now conditional */}
      {activeTab === 'manual' && (
        <div className="upload-section card">
          {/* Existing manual upload UI */}
        </div>
      )}

      {/* NEW: GitHub clone section */}
      {activeTab === 'github' && (
        <div className="upload-section card">
          <h2 className="section-title">
            <FiGithub className="section-icon" />
            Clone from GitHub
          </h2>

          <div className="form-group">
            <label>GitHub Repository URL</label>
            <input
              type="text"
              className="form-input"
              placeholder="https://github.com/user/repo or git@github.com:user/repo.git"
              value={githubUrl}
              onChange={(e) => setGithubUrl(e.target.value)}
            />
            <small>Supports both HTTPS and SSH URLs</small>
          </div>

          <div className="form-group">
            <label>Destination Path</label>
            <input
              type="text"
              className="form-input"
              placeholder="C:\projects\my-repo"
              value={cloneDestination}
              onChange={(e) => setCloneDestination(e.target.value)}
            />
            <small>Where to clone the repository (must be under C:\projects\)</small>
          </div>

          <div className="form-group">
            <label>Repository ID (Optional)</label>
            <input
              type="text"
              className="form-input"
              placeholder="Auto-generated from URL if not provided"
              value={repositoryId}
              onChange={(e) => setRepositoryId(e.target.value)}
            />
            <small>Unique identifier for this repository</small>
          </div>

          <div className="form-group">
            <label>Branch (Optional)</label>
            <input
              type="text"
              className="form-input"
              placeholder="main"
              value={cloneBranch}
              onChange={(e) => setCloneBranch(e.target.value)}
            />
            <small>Leave empty to use the default branch</small>
          </div>

          <div className="button-group">
            <button 
              className="btn btn-success" 
              onClick={handleClone}
              disabled={isCloning}
            >
              {isCloning ? (
                <>
                  <div className="spinner"></div>
                  Cloning...
                </>
              ) : (
                <>
                  <FiGithub size={16} />
                  Clone Repository
                </>
              )}
            </button>
          </div>

          {error && (
            <div className="alert alert-error">
              <FiX size={20} />
              <pre style={{ whiteSpace: 'pre-wrap' }}>{error}</pre>
            </div>
          )}

          {cloneResult && (
            <div className="alert alert-success">
              <FiCheckCircle size={20} />
              <div className="result-details">
                <h3>Repository Cloned Successfully!</h3>
                <div className="stats-grid-small">
                  <div className="stat-item">
                    <span className="stat-label">Repository ID</span>
                    <span className="stat-value">{cloneResult.repository_id}</span>
                  </div>
                  <div className="stat-item">
                    <span className="stat-label">Local Path</span>
                    <span className="stat-value">{cloneResult.local_path}</span>
                  </div>
                  <div className="stat-item">
                    <span className="stat-label">Files Found</span>
                    <span className="stat-value">{cloneResult.files_found}</span>
                  </div>
                </div>
                <p className="success-message">
                  You can now index this repository using the "Manual Path" tab.
                </p>
              </div>
            </div>
          )}
        </div>
      )}

      {/* Existing export and help sections */}
    </div>
  );
};

export default RepositoryManager;
```

## Error Handling

### Error Types and User Messages

| Error Type | HTTP Status | User Message | Suggestion |
|------------|-------------|--------------|------------|
| `invalid_url` | 422 | Invalid GitHub URL format | Use https://github.com/user/repo or git@github.com:user/repo.git |
| `invalid_path` | 422 | Path must be within C:/projects/ | Use a path like C:/projects/my-repo |
| `path_exists` | 409 | Directory already exists | Use a different path or delete the existing directory |
| `network` | 503 | Network error: Could not connect to GitHub | Check your internet connection and try again |
| `authentication` | 503 | Authentication failed | Configure Git credentials or use SSH for private repos |
| `not_found` | 503 | Repository not found | Check the URL and verify the repository is accessible |
| `branch_not_found` | 503 | Branch not found | Check the branch name or omit to use default branch |
| `git_error` | 503 | Git clone failed | See error details for more information |

## Dependencies

### Python Dependencies
```
GitPython==3.1.40  # For Git operations
```

Add to `backend/requirements.txt` or `pyproject.toml`.

### System Dependencies
- Git must be installed on the host system
- For SSH URLs, SSH keys must be configured

## Testing Strategy

### Unit Tests
- `test_validate_github_url()`: Test URL validation patterns
- `test_validate_destination_path()`: Test path validation logic
- `test_extract_repo_name()`: Test repository name extraction
- `test_generate_repository_id()`: Test ID generation

### Integration Tests
- `test_clone_public_repository()`: Clone a public GitHub repo
- `test_clone_to_invalid_path()`: Verify path validation
- `test_clone_existing_directory()`: Verify conflict handling
- `test_clone_nonexistent_repo()`: Verify 404 handling

### Manual Testing
1. Clone a public HTTPS repository
2. Clone a public SSH repository (if SSH configured)
3. Attempt to clone to an existing directory
4. Attempt to clone with an invalid URL
5. Attempt to clone a non-existent repository
6. Clone and then index the repository

## Security Considerations

1. **Path Traversal**: Validate all destination paths to prevent writing outside C:/projects/
2. **Command Injection**: Use GitPython's API, not shell commands
3. **Credential Exposure**: Never log or return Git credentials
4. **Private Repositories**: Require proper Git credential configuration on the host
5. **Resource Limits**: Consider adding timeout and repository size limits

## Performance Considerations

1. **Shallow Clone**: Use `depth=1` to clone only the latest commit (faster for large repos)
2. **Progress Feedback**: GitPython supports progress callbacks for real-time UI updates (future enhancement)
3. **Async Operations**: Consider making clone operations async for better UX (future enhancement)

## Future Enhancements

1. **Progress Streaming**: Real-time clone progress with percentage
2. **Credential Management**: Built-in GitHub token authentication
3. **Pull Updates**: Allow updating existing cloned repositories
4. **Multi-source Support**: GitLab, Bitbucket, generic Git URLs
5. **Submodule Support**: Handle repositories with submodules
6. **Branch Selection UI**: Fetch and display available branches before cloning

## Correctness Properties

*A property is a characteristic or behavior that should hold true across all valid executions of a system—essentially, a formal statement about what the system should do. Properties serve as the bridge between human-readable specifications and machine-verifiable correctness guarantees.*

### Property 1: URL Validation Correctness

*For any* GitHub URL string, the validation function SHALL accept it if and only if it matches the HTTPS format `https://github.com/{user}/{repo}` or SSH format `git@github.com:{user}/{repo}.git`

**Validates: Requirements 1.1**

### Property 2: Path Containment Safety

*For any* destination path string, the validation function SHALL accept it if and only if its resolved absolute path is a subdirectory of C:/projects/

**Validates: Requirements 1.2**

### Property 3: Clone Idempotency

*For any* GitHub URL and destination path, if the clone operation succeeds once, subsequent clone attempts to the same destination SHALL fail with a `path_exists` error

**Validates: Requirements 3.5**

### Property 4: Repository ID Generation Determinism

*For any* GitHub URL, calling the repository ID generation function multiple times with the same URL SHALL produce the same repository ID

**Validates: Requirements 1.4**

### Property 5: Error Type Classification Completeness

*For any* GitCommandError from GitPython, the error handler SHALL classify it into exactly one error type from the set {network, authentication, not_found, branch_not_found, git_error}

**Validates: Requirements 1.5, 2.4**

### Property 6: Repository Name Extraction Consistency

*For any* valid GitHub URL (HTTPS or SSH), the repository name extraction function SHALL return the same repository name regardless of whether the URL ends with `.git`

**Validates: Requirements 1.4**
