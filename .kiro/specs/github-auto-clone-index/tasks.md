# Implementation Plan: GitHub Repository Auto-Clone & Index

## Overview

Add GitHub repository cloning capability with GitPython integration. Users will be able to input a GitHub URL and have the system automatically clone and prepare repositories for indexing. Implementation includes backend Git service, FastAPI endpoints, and React UI components with comprehensive error handling.

## Tasks

- [x] 1. Set up backend infrastructure for Git operations
  - [x] 1.1 Create Git service module with validation utilities
    - Create `backend/services/git_service.py` with `GitService` class
    - Implement `validate_destination_path()` to ensure paths are within C:/projects/
    - Implement `extract_repo_name()` to parse repository names from URLs
    - Implement `generate_repository_id()` to create unique IDs from URLs
    - _Requirements: 1.1, 1.2_
  
  - [ ]* 1.2 Write unit tests for Git service utilities
    - Test URL validation patterns (HTTPS and SSH)
    - Test path validation and containment checks
    - Test repository name extraction from various URL formats
    - Test repository ID generation consistency
    - _Requirements: 1.1, 1.2, 1.4_

- [x] 2. Implement Git clone functionality
  - [x] 2.1 Add clone_repository method to GitService
    - Implement GitPython-based cloning with depth=1 for performance
    - Add branch parameter support (optional, defaults to default branch)
    - Count files after successful clone
    - Return tuple of (local_path, file_count)
    - _Requirements: 1.3, 3.1, 3.2, 3.3_
  
  - [x] 2.2 Implement comprehensive error handling for clone operations
    - Parse GitCommandError to classify errors (network, authentication, not_found, branch_not_found)
    - Create custom `GitCloneError` exception with error_type, detail, suggestion fields
    - Handle path exists conflict (409 status)
    - Handle network and authentication errors (503 status)
    - _Requirements: 1.5, 2.4, 3.4_
  
  - [ ]* 2.3 Write integration tests for clone operations
    - Test successful clone of public HTTPS repository
    - Test clone failure scenarios (invalid URL, path exists, network error)
    - Test repository ID auto-generation
    - Mock GitPython to avoid network calls during tests
    - _Requirements: 1.3, 1.5, 3.5_

- [x] 3. Create backend API schemas and endpoints
  - [x] 3.1 Create schemas for Git operations
    - Create `backend/schemas/git.py` with `GitHubCloneRequest`, `CloneResponse`, `CloneError` models
    - Add Pydantic validators for github_url and destination_path
    - Implement URL format validation (HTTPS and SSH patterns)
    - Implement path containment validation
    - _Requirements: 1.1, 1.2_
  
  - [x] 3.2 Add POST /repositories/clone endpoint
    - Update `backend/routers/repositories.py` with new endpoint
    - Implement dependency injection for `GitService`
    - Call `git_service.clone_repository()` with request parameters
    - Create Repository node in Neo4j with github_url and local_path
    - Return `CloneResponse` with repository metadata
    - Map exceptions to appropriate HTTP status codes (409, 422, 503)
    - _Requirements: 1.3, 1.4, 3.5_
  
  - [ ]* 3.3 Write API endpoint tests
    - Test successful clone response structure
    - Test error responses for invalid inputs
    - Test conflict handling for existing directories
    - Test repository creation in Neo4j
    - _Requirements: 1.3, 1.5, 3.5_

- [x] 4. Checkpoint - Ensure all backend tests pass
  - Ensure all tests pass, ask the user if questions arise.

- [x] 5. Implement frontend API client integration
  - [x] 5.1 Add cloneGitHubRepository API function
    - Update `frontend/src/services/api.js` with new function
    - Accept parameters: githubUrl, destinationPath, repositoryId (optional), branch (optional)
    - POST to `/repositories/clone` endpoint
    - Return response data including repository_id, local_path, files_found
    - _Requirements: 1.3, 4.1_
  
  - [ ]* 5.2 Write unit tests for API client function
    - Test request payload structure
    - Test response parsing
    - Mock axios for isolated testing
    - _Requirements: 1.3_

- [x] 6. Build GitHub clone UI components
  - [x] 6.1 Add GitHub clone tab to RepositoryManager
    - Update `frontend/src/pages/RepositoryManager.jsx` with tab selector
    - Add state for: activeTab, githubUrl, cloneDestination, cloneBranch, isCloning, cloneResult
    - Implement tab switching between 'manual' and 'github'
    - Render existing manual upload form conditionally when activeTab === 'manual'
    - _Requirements: 4.1, 4.2, 4.3_
  
  - [x] 6.2 Create GitHub clone form UI
    - Add GitHub URL input field with placeholder for HTTPS/SSH formats
    - Add destination path input with C:\projects\ guidance
    - Add optional repository ID input (auto-generated hint)
    - Add optional branch input field
    - Add "Clone Repository" button with loading spinner
    - Display help text for each input field
    - _Requirements: 2.1, 4.2_
  
  - [x] 6.3 Implement clone operation handler
    - Create `handleClone()` async function
    - Validate required fields (githubUrl, cloneDestination)
    - Call `cloneGitHubRepository()` API function
    - Handle loading state with `isCloning` flag
    - Update `cloneResult` on success
    - Parse and display error messages with suggestions on failure
    - Prompt user to index after successful clone
    - _Requirements: 1.3, 2.2, 2.3, 2.4_
  
  - [x] 6.4 Add success and error feedback UI
    - Display success alert with repository_id, local_path, files_found
    - Show "Index now?" prompt after successful clone
    - Display error alert with error_type, detail, and suggestion
    - Format multi-line error messages with <pre> tag
    - Add icons for visual feedback (FiGithub, FiCheckCircle, FiX)
    - _Requirements: 2.2, 2.3, 2.4, 2.5_

- [x] 7. Add styling for GitHub clone UI
  - [x] 7.1 Create styles for tab selector and clone form
    - Update `frontend/src/pages/RepositoryManager.css` with new styles
    - Style tab-selector with active state indication
    - Style form inputs and help text
    - Style success/error alerts with appropriate colors
    - Add responsive layout for smaller screens
    - _Requirements: 4.2_

- [x] 8. Add Python dependencies
  - [x] 8.1 Add GitPython to project dependencies
    - Add `GitPython==3.1.40` to `backend/requirements.txt`
    - Update project documentation with Git system requirement
    - _Requirements: 1.3, 3.1_

- [ ] 9. Final checkpoint and integration verification
  - [ ] 9.1 End-to-end manual testing
    - Test cloning public HTTPS repository
    - Test cloning with invalid URL formats
    - Test cloning to existing directory
    - Test repository ID auto-generation
    - Test indexing immediately after clone
    - Verify Neo4j repository node creation
    - _Requirements: 1.1 - 4.4_
  
  - [ ] 9.2 Ensure all tests pass
    - Run backend unit tests
    - Run integration tests
    - Run frontend tests
    - Ensure all tests pass, ask the user if questions arise.

## Notes

- Tasks marked with `*` are optional and can be skipped for faster MVP
- The existing POST /repositories/{id}/index endpoint remains unchanged
- Git must be installed on the host system
- For SSH URLs, SSH keys must be configured in advance
- Shallow clones (depth=1) are used for performance
- All file paths use forward slashes for cross-platform compatibility

## Task Dependency Graph

```json
{
  "waves": [
    { "id": 0, "tasks": ["1.1", "3.1", "8.1"] },
    { "id": 1, "tasks": ["1.2", "2.1"] },
    { "id": 2, "tasks": ["2.2"] },
    { "id": 3, "tasks": ["2.3", "3.2"] },
    { "id": 4, "tasks": ["3.3", "5.1"] },
    { "id": 5, "tasks": ["5.2", "6.1"] },
    { "id": 6, "tasks": ["6.2"] },
    { "id": 7, "tasks": ["6.3"] },
    { "id": 8, "tasks": ["6.4", "7.1"] },
    { "id": 9, "tasks": ["9.1"] },
    { "id": 10, "tasks": ["9.2"] }
  ]
}
```
