# Implementation Plan: Improved Impact Analysis Entity Selection

## Overview

This feature addresses two concerns: (1) Fix the critical bug where Impact Analysis returns empty results despite Neo4j containing relationship data, and (2) Replace the single flat dropdown with an intuitive two-stage entity selector that shows source entities first, then their related targets (callers and callees). The bug fix is implemented first to ensure the feature is functional before UX improvements.

## Tasks

- [x] 1. **PRIORITY: Fix empty results bug in backend**
  - [x] 1.1 Add context field to ExplanationResult dataclass
    - Update `analyzer/rag/explanation_service.py`
    - Add `context: Optional[Any] = None` field to `ExplanationResult` dataclass
    - Store the `graph_context` (CodeContext) returned by retriever on the ExplanationResult
    - Modify `explain()` method to capture and store context from step 1 graph retrieval
    - _Requirements: 4.5_
  
  - [x] 1.2 Create CodeContext response schemas
    - Update `backend/schemas/explanation.py`
    - Create `EntitySummary` Pydantic model with id, name, label, file_path fields
    - Create `CodeContextPayload` Pydantic model with callers, callees, related lists
    - Add `context: Optional[CodeContextPayload] = None` field to `ExplanationResponse`
    - _Requirements: 4.5_
  
  - [x] 1.3 Map CodeContext to response in from_explanation_result
    - Update `ExplanationResponse.from_explanation_result()` classmethod
    - Check if `result.context` exists and is not None
    - Call `result.context.to_dict()` to get dictionary representation
    - Map dictionary to `CodeContextPayload` structure
    - Populate callers, callees, related lists from context dict
    - _Requirements: 4.5_
  
  - [ ]* 1.4 Write unit tests for context mapping
    - Test ExplanationResult with and without context
    - Test CodeContextPayload serialization
    - Test from_explanation_result with populated context
    - Verify callers/callees/related arrays are correctly mapped
    - _Requirements: 4.5_

- [x] 2. **PRIORITY: Fix empty results bug in frontend**
  - [x] 2.1 Update ImpactAnalysis.jsx response mapping
    - Update `frontend/src/pages/ImpactAnalysis.jsx`
    - Fix `response.context?.callers` mapping to use nullish coalescing: `(response.context?.callers ?? [])`
    - Fix `response.context?.callees` mapping similarly
    - Fix `response.context?.related` mapping similarly
    - Map entity fields correctly: `e.name`, `e.file_path`, `e.id`
    - _Requirements: 4.5_
  
  - [ ]* 2.2 Write integration tests for bug fix
    - Mock API response with populated context field
    - Verify directCallers, callees, related arrays are populated
    - Test rendering with actual relationship data
    - _Requirements: 4.5_

- [x] 3. Checkpoint - Bug fix complete and verified
  - Manually test Impact Analysis with an entity that has CALLS relationships
  - Verify non-empty results are now displayed
  - Ensure all tests pass, ask the user if questions arise.

- [ ] 4. Implement backend entity relationship endpoints (verify existing)
  - [~] 4.1 Verify GET /graph/entities endpoint exists
    - Read `backend/routers/graph.py` to confirm endpoint
    - Verify it accepts repository_id query parameter
    - Verify it returns list of entities with id, name, label, file_path
    - Document any needed changes
    - _Requirements: 1.1, 1.2, 1.3_
  
  - [~] 4.2 Verify GET /graph/entity/{id}/callers endpoint exists
    - Confirm endpoint returns direct callers of an entity
    - Verify response format matches EntitySummary structure
    - _Requirements: 2.1_
  
  - [~] 4.3 Verify GET /graph/entity/{id}/callees endpoint exists
    - Confirm endpoint returns direct callees of an entity
    - Verify response format matches EntitySummary structure
    - _Requirements: 2.1_

- [ ] 5. Create frontend utility functions for entity formatting
  - [~] 5.1 Create formatEntityLabel utility
    - Add to `frontend/src/pages/ImpactAnalysis.jsx` or separate utils file
    - Extract filename from file_path (last segment)
    - Add "(Class)" suffix for Class entities
    - Add parent class prefix for Method entities when parent_class present
    - Format as: `{prefix}{name}{typeTag} [{fileName}]`
    - _Requirements: 7.1, 7.2, 7.3_
  
  - [~] 5.2 Create cleanFilePath utility (if not exists)
    - Remove `/projects/{repo}/` prefix from file paths
    - Return relative path from repository root
    - _Requirements: 7.4_
  
  - [ ]* 5.3 Write unit tests for formatting utilities
    - Test formatEntityLabel with Function, Method, Class entities
    - Test cleanFilePath with various path formats
    - _Requirements: 7.1, 7.2, 7.3, 7.4_

- [ ] 6. Build two-stage entity selector components
  - [~] 6.1 Create SourceEntitySelect component structure
    - Update `frontend/src/pages/ImpactAnalysis.jsx` with new component state
    - Add state: allEntities, loadingEntities, sourceEntityId, sourceFilter
    - Create SourceEntitySelect JSX section with dropdown and filter input
    - Group entities by file_path using <optgroup> elements
    - Use formatEntityLabel for option text
    - Add title attribute with full path for hover tooltip
    - _Requirements: 1.1, 1.2, 1.3, 6.1, 6.2, 7.1_
  
  - [~] 6.2 Implement source entity filter
    - Create EntityFilterInput component (or inline input)
    - Filter entities client-side by name and file_path (case-insensitive substring)
    - Update displayed options based on filter
    - Show "No matches found" when filter yields empty results
    - _Requirements: 6.1, 6.2, 6.3, 6.4, 6.5_
  
  - [~] 6.3 Load all entities on component mount
    - Call GET /graph/entities?repository_id={id} on mount or repo change
    - Populate allEntities state
    - Handle loading state with loadingEntities flag
    - Handle errors and display appropriate message
    - Show "No entities available - index the repository first" when empty
    - _Requirements: 1.1, 1.2, 1.3, 1.4_

- [ ] 7. Implement target entity selector with relationship filtering
  - [~] 7.1 Create TargetEntitySelect component structure
    - Add state: relatedEntities (object with callers/callees arrays), loadingRelated, targetEntityId, targetFilter
    - Create TargetEntitySelect JSX section with dropdown and filter input
    - Group by relationship type using <optgroup label="Callers"> and <optgroup label="Callees">
    - Use formatEntityLabel for option text
    - _Requirements: 2.1, 2.2, 2.3, 2.4, 7.1_
  
  - [~] 7.2 Fetch related entities on source selection
    - When sourceEntityId changes, fetch both callers and callees
    - Call GET /graph/entity/{id}/callers
    - Call GET /graph/entity/{id}/callees
    - Merge results into relatedEntities state
    - Handle loading state with loadingRelated flag
    - _Requirements: 2.1, 2.2_
  
  - [~] 7.3 Implement fallback for entities with no relationships
    - Check if both callers and callees arrays are empty
    - Display "No related entities found" optgroup
    - Show all entities as fallback with label "All entities (no relationships found)"
    - _Requirements: 2.3_
  
  - [~] 7.4 Implement target entity filter
    - Filter relatedEntities by name and file_path (case-insensitive)
    - Preserve optgroup structure while filtering
    - Show "No matches found" when filter yields empty results
    - _Requirements: 6.1, 6.2, 6.3, 6.5_

- [ ] 8. Wire up impact analysis trigger
  - [~] 8.1 Implement analysis trigger on target selection
    - When targetEntityId changes (and is not empty), call analyzeChangeImpact
    - Pass targetEntityId as the subject of analysis (entity being analyzed for impact)
    - Update analysisResult state with response
    - Handle loading with loadingAnalysis flag
    - _Requirements: 2.5, 3.1_
  
  - [~] 8.2 Implement auto-selection behavior
    - After related entities load, auto-select first target entity
    - Trigger analysis automatically after auto-selection
    - _Requirements: 2.5_
  
  - [~] 8.3 Add reset behavior on source or repository change
    - When selectedRepositoryId changes, reset both sourceEntityId and targetEntityId
    - When sourceEntityId changes, reset targetEntityId
    - Clear previous analysis results
    - _Requirements: 1.5, 2.1_

- [ ] 9. Update ImpactResults display
  - [~] 9.1 Verify existing results rendering works with bug fix
    - Ensure directCallers section renders correctly with populated data
    - Ensure callees section renders correctly
    - Ensure related entities section renders correctly
    - Ensure affected files section renders correctly
    - Verify empty state messages display when sections are empty
    - _Requirements: 3.5_
  
  - [~] 9.2 Add relationship type indicators
    - Display relationship types between source and target when available
    - Highlight direct relationships in the UI
    - Show connection path for indirect relationships
    - Show "No direct relationship found" when appropriate
    - _Requirements: 3.1, 3.2, 3.3, 3.4_

- [ ] 10. Add error handling and loading states
  - [~] 10.1 Handle entity list load failures
    - Display error banner when GET /graph/entities fails
    - Disable both dropdowns on error
    - Show retry option
    - _Requirements: 1.2_
  
  - [~] 10.2 Handle callers/callees fetch failures
    - Log warning to console
    - Show fallback "all entities" in target dropdown
    - Don't block user interaction
    - _Requirements: 2.2_
  
  - [~] 10.3 Handle impact analysis failures
    - Display inline error message
    - Preserve entity selections
    - Allow retry without resetting selections
    - _Requirements: 3.1_

- [ ] 11. Add styling for two-stage selector
  - [~] 11.1 Create styles for EntitySelectorBar
    - Update `frontend/src/pages/ImpactAnalysis.css`
    - Style two-dropdown layout with horizontal spacing
    - Style filter inputs with search icon
    - Style optgroup labels for visual hierarchy
    - Add loading spinner styles for dropdowns
    - Style disabled states
    - _Requirements: 1.1, 2.1, 6.1_
  
  - [~] 11.2 Add responsive layout adjustments
    - Stack dropdowns vertically on small screens
    - Ensure touch-friendly sizing on mobile
    - _Requirements: 1.1_

- [ ] 12. Final checkpoint and end-to-end testing
  - [~] 12.1 Manual testing of all workflows
    - Test selecting source entity and viewing related targets
    - Test selecting target and viewing impact analysis
    - Test entity with many callers and callees (grouping)
    - Test entity with no relationships (fallback)
    - Test filter functionality in both dropdowns
    - Test error scenarios (API failures, empty data)
    - Test repository switching (state reset)
    - Verify bug fix: non-empty results for entities with relationships
    - _Requirements: 1.1 - 7.4_
  
  - [~] 12.2 Ensure all tests pass
    - Run backend unit tests
    - Run integration tests for bug fix
    - Run frontend component tests
    - Ensure all tests pass, ask the user if questions arise.

## Notes

- Tasks marked with `*` are optional and can be skipped for faster MVP
- **Priority tasks (1.x and 2.x) fix the critical empty results bug**
- Bug fix must be completed and tested before UX improvements
- No new backend endpoints are required for two-stage selector
- Target dropdown shows entities that are directly connected to source
- Impact analysis is performed on the target entity (what happens if target changes)
- All existing API endpoints remain unchanged
- Filter operations are client-side only (no API calls)
- Entity labels include file context for disambiguation

## Task Dependency Graph

```json
{
  "waves": [
    { "id": 0, "tasks": ["1.1", "1.2"] },
    { "id": 1, "tasks": ["1.3"] },
    { "id": 2, "tasks": ["1.4", "2.1"] },
    { "id": 3, "tasks": ["2.2", "4.1"] },
    { "id": 4, "tasks": ["4.2", "4.3", "5.1"] },
    { "id": 5, "tasks": ["5.2", "5.3"] },
    { "id": 6, "tasks": ["6.1"] },
    { "id": 7, "tasks": ["6.2", "6.3"] },
    { "id": 8, "tasks": ["7.1"] },
    { "id": 9, "tasks": ["7.2"] },
    { "id": 10, "tasks": ["7.3", "7.4"] },
    { "id": 11, "tasks": ["8.1"] },
    { "id": 12, "tasks": ["8.2", "8.3"] },
    { "id": 13, "tasks": ["9.1"] },
    { "id": 14, "tasks": ["9.2", "10.1"] },
    { "id": 15, "tasks": ["10.2", "10.3", "11.1"] },
    { "id": 16, "tasks": ["11.2"] },
    { "id": 17, "tasks": ["12.1"] },
    { "id": 18, "tasks": ["12.2"] }
  ]
}
```
