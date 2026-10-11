# Requirements: Indexing Progress Bar with Smart Error Handling

## Overview
Replace the current binary "indexing complete" feedback with real-time progress tracking, intelligent error handling for unsupported languages, and clear messaging about what was indexed.

## Requirement 1
**User Story:** As a user, I want to see real-time progress during repository indexing, so that I understand how long the process will take and what stage it's currently in.

### Acceptance Criteria
1. WHEN indexing starts THEN the system SHALL display a progress bar with percentage completion
2. WHEN each indexing stage completes THEN the system SHALL update the progress bar and display the current stage name
3. WHEN the system is scanning files THEN the progress indicator SHALL show "Scanning files..."
4. WHEN the system is parsing and extracting code THEN the progress indicator SHALL show "Parsing and extracting..." with file count
5. WHEN the system is chunking and embedding THEN the progress indicator SHALL show "Chunking and embedding..." with chunk count
6. WHEN the system is building the graph THEN the progress indicator SHALL show "Building knowledge graph..."
7. WHEN all stages complete THEN the system SHALL show a final summary with statistics

## Requirement 2
**User Story:** As a user, I want to be warned when my repository contains unsupported file types, so that I understand what will and won't be analyzed.

### Acceptance Criteria
1. WHEN scanning finds no Python or Java files THEN the system SHALL display an error message and cancel indexing
2. WHEN scanning finds mostly unsupported languages but some Python/Java THEN the system SHALL display a warning with counts
3. WHEN the warning is displayed THEN the system SHALL list the supported and unsupported file counts by language
4. WHEN the warning is displayed THEN the system SHALL allow the user to proceed or cancel
5. WHEN the user proceeds after a warning THEN the system SHALL continue indexing only the supported files

## Requirement 3
**User Story:** As a user, I want clear messaging about what was found versus what was skipped during indexing, so that I understand the completeness of the analysis.

### Acceptance Criteria
1. WHEN indexing completes THEN the system SHALL display total files scanned
2. WHEN indexing completes THEN the system SHALL display files successfully indexed by language
3. WHEN indexing completes THEN the system SHALL display files skipped with reasons (unsupported language, parse errors, etc.)
4. WHEN parse errors occur THEN the system SHALL list the affected files and error types
5. WHEN indexing completes partially THEN the system SHALL clearly distinguish between success, partial success, and failure

## Requirement 4
**User Story:** As a system, I want to stream indexing progress from the backend to the frontend in real-time, so that the UI can display live updates.

### Acceptance Criteria
1. WHEN indexing starts THEN the backend SHALL open a streaming connection (WebSocket or SSE)
2. WHEN each indexing stage completes THEN the backend SHALL emit a progress event with stage name and metrics
3. WHEN file scanning completes THEN the backend SHALL emit an event with file counts by language
4. WHEN parsing completes THEN the backend SHALL emit an event with success and failure counts
5. WHEN indexing completes or fails THEN the backend SHALL emit a final event and close the connection
6. WHEN the connection is lost THEN the frontend SHALL display an error and allow the user to check status manually

## Requirement 5
**User Story:** As a developer, I want the progress tracking to integrate with the existing logging infrastructure, so that debugging and monitoring are consistent.

### Acceptance Criteria
1. WHEN progress events are emitted THEN the system SHALL also log them to the backend logs
2. WHEN the indexing pipeline runs THEN the system SHALL emit structured log events matching the streaming events
3. WHEN errors occur THEN the system SHALL log full stack traces while sending user-friendly messages to the frontend
4. WHEN indexing completes THEN the system SHALL log a summary of all metrics
5. WHEN retrieving past indexing status THEN the system SHALL return the same detailed breakdown
