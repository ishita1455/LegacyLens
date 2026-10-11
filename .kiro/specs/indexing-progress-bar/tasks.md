# Implementation Plan: Indexing Progress Bar with Smart Error Handling

## Overview

Replace the synchronous POST indexing endpoint with a Server-Sent Events (SSE) streaming approach that provides real-time progress updates. The implementation includes backend progress events, intelligent language detection with warnings, comprehensive error handling, and a live progress UI with stage-by-stage feedback.

## Tasks

- [x] 1. Create backend data models and schemas
  - [x] 1.1 Create progress event schemas
    - Create `backend/schemas/progress.py` with Stage literal type
    - Define `LanguageBreakdown` dataclass with python, java, other, total counts
    - Define `SkippedFile` dataclass with path and reason
    - Define `ProgressEvent` dataclass with all progress fields
    - Add `STAGE_PERCENT` mapping dictionary (scanning:20, parsing:45, embedding:75, graph_building:95, complete:100)
    - _Requirements: 1.1, 1.2, 1.6, 1.7_
  
  - [ ]* 1.2 Write unit tests for schema models
    - Test `LanguageBreakdown.supported` property calculation
    - Test `LanguageBreakdown.supported_ratio` property calculation
    - Test `ProgressEvent` serialization to dict
    - _Requirements: 1.1, 2.2, 2.3_

- [ ] 2. Implement backend streaming indexing service
  - [ ] 2.1 Create indexing progress service module
    - Create `backend/services/indexing_progress_service.py`
    - Implement `run_indexing_with_progress()` generator function
    - Yield `ProgressEvent` after each pipeline stage
    - Define `WARN_THRESHOLD = 0.10` constant
    - _Requirements: 1.1, 1.2, 4.1, 4.2, 5.1, 5.2_
  
  - [ ] 2.2 Implement scanning stage with language detection
    - Call `scan_repository()` and catch `RepositoryScanError`
    - Build `LanguageBreakdown` from manifest
    - Check for zero supported files → yield error event and return
    - Check for low support ratio (<10%) → set `is_warning=True`
    - Yield scanning stage event with language breakdown
    - _Requirements: 1.3, 2.1, 2.2, 2.3, 2.4_
  
  - [ ] 2.3 Implement parsing stage with error tracking
    - Loop through supported files from manifest
    - Parse each file using language-specific parser
    - Track parse failures in `skipped_files` list
    - Yield parsing stage event with files_parsed, files_failed, skipped_files
    - _Requirements: 1.4, 3.4, 5.3_
  
  - [ ] 2.4 Implement embedding stage
    - Call `pipeline.run()` with repository files
    - Catch exceptions and yield error event
    - Yield embedding stage event with chunks_created, chunks_indexed
    - Include any errors from pipeline stats
    - _Requirements: 1.5, 5.3_
  
  - [ ] 2.5 Implement graph building stage
    - Apply graph schema
    - Call `build_repository_graph()` with repository files
    - Calculate graph_nodes and graph_edges from result
    - Catch exceptions and add to errors list
    - Yield graph_building stage event
    - _Requirements: 1.6, 5.3_
  
  - [ ] 2.6 Implement completion stage with summary
    - Determine final status (completed, partial, or failed)
    - Yield complete stage event with all accumulated metrics
    - Include language breakdown, file counts, chunk counts, graph metrics, skipped files, errors
    - _Requirements: 1.7, 3.1, 3.2, 3.3, 3.4, 3.5, 5.4_
  
  - [ ]* 2.7 Write unit tests for progress service
    - Test zero supported files produces error event
    - Test low support ratio produces warning event
    - Test parse errors are tracked in skipped_files
    - Test progress percent is monotonically increasing
    - Mock scan_repository and pipeline components
    - _Requirements: 2.1, 2.2, 2.3, 2.4_

- [ ] 3. Checkpoint - Backend service layer complete
  - Ensure all tests pass, ask the user if questions arise.

- [ ] 4. Add SSE endpoint to FastAPI router
  - [ ] 4.1 Create SSE streaming endpoint
    - Add GET `/repositories/{repository_id}/index/progress` endpoint in `backend/routers/repositories.py`
    - Accept `repository_path` query parameter
    - Translate path using `translate_to_container_path()`
    - Check path is within container mount
    - Ensure repository node exists in Neo4j (create if missing)
    - _Requirements: 4.1, 4.5, 5.1_
  
  - [ ] 4.2 Implement SSE stream generator
    - Create `_gen()` generator function that calls `run_indexing_with_progress()`
    - Serialize each `ProgressEvent` to JSON using dataclasses.asdict
    - Format as SSE data lines: `data: {json}\n\n`
    - On complete event, persist stats to `_STATUS_STORE` for GET /index/status compatibility
    - Return `StreamingResponse` with media_type="text/event-stream"
    - _Requirements: 4.2, 4.3, 4.5, 5.2_
  
  - [ ] 4.3 Add SSE response headers
    - Set Cache-Control: no-cache
    - Set X-Accel-Buffering: no (disable nginx buffering)
    - _Requirements: 4.1_
  
  - [ ]* 4.4 Write API endpoint tests
    - Test SSE stream format
    - Test error handling for invalid paths
    - Test repository node creation
    - Test final stats persistence
    - _Requirements: 4.1, 4.2, 4.5_

- [ ] 5. Implement frontend API client for SSE
  - [ ] 5.1 Add openIndexingStream function to API service
    - Update `frontend/src/services/api.js` with new function
    - Accept repositoryId, repositoryPath, onEvent callback, onError callback
    - Create EventSource with query parameters
    - Parse JSON from each SSE message
    - Call onEvent with parsed ProgressEvent
    - Close stream on complete or error stage
    - Handle EventSource.onerror
    - Return EventSource instance for manual abort
    - _Requirements: 4.1, 4.6_
  
  - [ ]* 5.2 Write unit tests for SSE client
    - Mock EventSource
    - Test event parsing
    - Test stream closure on complete
    - Test error handling
    - _Requirements: 4.1, 4.6_

- [ ] 6. Create frontend progress UI components
  - [ ] 6.1 Create IndexingProgressPanel component
    - Create `frontend/src/components/IndexingProgressPanel.jsx`
    - Accept props: events, onProceed, onCancel, isPaused
    - Define STAGE_LABELS mapping for display names
    - Render progress bar with dynamic width based on latest event percent
    - Display stage label with percent and message
    - _Requirements: 1.1, 1.2_
  
  - [ ] 6.2 Implement warning banner with user actions
    - Conditionally render warning banner when `is_warning=true` and `isPaused=true`
    - Display warning message and language breakdown
    - Show Proceed and Cancel action buttons
    - Call onProceed and onCancel props
    - _Requirements: 2.4, 2.5_
  
  - [ ] 6.3 Implement error state display
    - Conditionally render error alert when stage === 'error'
    - Display error message with icon
    - Show specific message for zero supported files case
    - _Requirements: 2.1_
  
  - [ ] 6.4 Implement completion summary display
    - Conditionally render completion summary when stage === 'complete'
    - Display stats grid with all metrics (files, chunks, graph nodes/edges)
    - Create StatItem component for key-value pairs
    - Show language breakdown with Python, Java, Other counts
    - _Requirements: 1.7, 3.1, 3.2, 3.3_
  
  - [ ] 6.5 Add skipped files and errors sections
    - Create SkippedFilesSection component to list skipped files with reasons
    - Create ErrorsSection component to list errors
    - Conditionally render when arrays are non-empty
    - _Requirements: 3.4, 5.3_

- [ ] 7. Add component styling
  - [ ] 7.1 Create IndexingProgressPanel CSS
    - Create `frontend/src/components/IndexingProgressPanel.css`
    - Style progress-track and progress-fill with animations
    - Style warning-banner with yellow theme
    - Style alert-error with red theme
    - Style alert-success with green theme
    - Style stats-grid-small for metrics display
    - Style action buttons
    - _Requirements: 1.1, 2.4_

- [ ] 8. Integrate progress panel into RepositoryManager
  - [ ] 8.1 Update RepositoryManager component state
    - Add state for progressEvents, isPaused, streamRef in `frontend/src/pages/RepositoryManager.jsx`
    - Import IndexingProgressPanel and openIndexingStream
    - _Requirements: 1.1, 4.1_
  
  - [ ] 8.2 Refactor handleIndex to use SSE streaming
    - Replace existing indexRepository POST call with openIndexingStream
    - Accumulate events in progressEvents array
    - Set isPaused when warning event received
    - Update isIndexing flag on complete or error
    - Store EventSource reference in streamRef
    - _Requirements: 1.1, 1.2, 2.4, 4.1, 4.2_
  
  - [ ] 8.3 Implement warning acknowledgement handlers
    - Create handleProceed() to clear isPaused flag
    - Create handleCancel() to close stream and reset state
    - _Requirements: 2.5_
  
  - [ ] 8.4 Replace result display with progress panel
    - Remove existing spinner and result JSX
    - Conditionally render IndexingProgressPanel when progressEvents.length > 0
    - Pass events, onProceed, onCancel, isPaused props
    - _Requirements: 1.1, 1.7_

- [ ] 9. Final checkpoint and end-to-end testing
  - [ ] 9.1 Manual testing of all scenarios
    - Test repository with 100% supported files (Python/Java)
    - Test repository with <10% supported files (warning flow)
    - Test repository with 0 supported files (error flow)
    - Test repository with parse errors
    - Test connection loss during streaming
    - Verify progress bar animations
    - Verify completion summary accuracy
    - _Requirements: 1.1 - 5.5_
  
  - [ ] 9.2 Ensure all tests pass
    - Run backend unit tests
    - Run integration tests
    - Run frontend component tests
    - Ensure all tests pass, ask the user if questions arise.

## Notes

- Tasks marked with `*` are optional and can be skipped for faster MVP
- The existing POST /repositories/{id}/index endpoint remains unchanged
- SSE stream does not pause server-side; isPaused flag controls UI only
- Warning threshold is set at 10% supported files
- Progress percentages are predetermined per stage for UX consistency
- All error messages include user-friendly suggestions where applicable

## Task Dependency Graph

```json
{
  "waves": [
    { "id": 0, "tasks": ["1.1"] },
    { "id": 1, "tasks": ["1.2", "2.1"] },
    { "id": 2, "tasks": ["2.2"] },
    { "id": 3, "tasks": ["2.3", "2.4"] },
    { "id": 4, "tasks": ["2.5"] },
    { "id": 5, "tasks": ["2.6"] },
    { "id": 6, "tasks": ["2.7", "4.1"] },
    { "id": 7, "tasks": ["4.2"] },
    { "id": 8, "tasks": ["4.3"] },
    { "id": 9, "tasks": ["4.4", "5.1"] },
    { "id": 10, "tasks": ["5.2", "6.1"] },
    { "id": 11, "tasks": ["6.2", "6.3"] },
    { "id": 12, "tasks": ["6.4"] },
    { "id": 13, "tasks": ["6.5", "7.1"] },
    { "id": 14, "tasks": ["8.1"] },
    { "id": 15, "tasks": ["8.2"] },
    { "id": 16, "tasks": ["8.3", "8.4"] },
    { "id": 17, "tasks": ["9.1"] },
    { "id": 18, "tasks": ["9.2"] }
  ]
}
```
