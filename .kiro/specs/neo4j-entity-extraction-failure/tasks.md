# Implementation Plan

## Overview
This plan addresses three UI display bugs affecting successfully-indexed Neo4j entities:
1. Schema mismatch: Backend returns `label`, frontend filters by `entity_type`
2. File path pollution: Paths contain `/projects/` prefix causing duplicate repo names
3. Missing graph controls: Knowledge Graph lacks zoom/pan interaction

## Phase 1: Exploration Tests (Before Fix)

- [x] 1. Write bug condition exploration tests
  - **Property 1: Bug Condition** - Entity Schema and Display Issues
  - **CRITICAL**: These tests MUST FAIL on unfixed code - failure confirms the bugs exist
  - **DO NOT attempt to fix the tests or the code when they fail**
  - **NOTE**: These tests encode the expected behavior - they will validate the fixes when they pass after implementation
  - **GOAL**: Surface counterexamples that demonstrate the three bugs exist
  
  **Test 1a: Schema Mismatch Test**
  - Call GET `/graph/entities?repository_id={id}` endpoint
  - Assert each entity in response has `entity_type` field (WILL FAIL - field doesn't exist)
  - Assert `entity_type === label.toLowerCase()` (WILL FAIL - field doesn't exist)
  - Document counterexample: Response has `label: "Class"` but no `entity_type` field
  - _Requirements: 2.1, 2.3_
  
  **Test 1b: File Path Pollution Test**
  - Load CodeExplorer component with SketchFill repository
  - Inspect rendered file tree structure
  - Assert file paths do NOT contain `/projects/` prefix (WILL FAIL - prefix exists)
  - Assert file paths do NOT show duplicate repository names (WILL FAIL - duplicates exist)
  - Document counterexample: Tree shows `SketchFill/projects/SketchFill/src/...` instead of `SketchFill/src/...`
  - _Requirements: 2.2_
  
  **Test 1c: Missing Graph Controls Test**
  - Render Knowledge Graph component with 50+ nodes
  - Check if D3 zoom behavior is attached to SVG (WILL FAIL - not attached)
  - Attempt mouse wheel zoom interaction (WILL FAIL - no response)
  - Attempt drag to pan interaction (WILL FAIL - no response)
  - Document counterexample: SVG has no zoom behavior, graph is not interactive beyond node dragging
  - _Requirements: 2.2_
  
  **Test 1d: Frontend Filter Test**
  - Load entities in CodeExplorer
  - Run filter: `entities.filter(e => e.entity_type === 'class')` (WILL FAIL - returns empty array)
  - Assert filter returns classes with matching entity_type (WILL FAIL - field doesn't exist)
  - Document counterexample: Filter returns `[]` despite entities having `label: "Class"`
  - _Requirements: 2.1_
  
  **EXPECTED OUTCOME**: All tests FAIL, confirming the three bugs exist
  - Schema mismatch: `entity_type` field is missing
  - File path pollution: `/projects/` prefix causes duplicate repo names
  - Missing controls: No D3 zoom behavior on graph
  
  Mark task complete when tests are written, run, and failures are documented

## Phase 2: Preservation Tests (Before Fix)

- [x] 2. Write preservation property tests (BEFORE implementing fixes)
  - **Property 2: Preservation** - Existing Functionality Must Remain Unchanged
  - **IMPORTANT**: Follow observation-first methodology
  - Observe behavior on UNFIXED code for non-affected areas
  - Write property-based tests capturing observed behavior patterns
  - Run tests on UNFIXED code
  - **EXPECTED OUTCOME**: Tests PASS (confirms baseline behavior to preserve)
  
  **Test 2a: Neo4j Label Field Preservation**
  - Query Neo4j: `MATCH (n:Class) RETURN n LIMIT 1`
  - Observe: Node has label "Class" (capitalized) in unfixed code
  - Write test: Assert all Neo4j nodes use capitalized labels ('Class', 'Function', 'Method', 'File')
  - Verify test PASSES on unfixed code
  - _Requirements: 3.1, 3.2, 3.3, 3.4_
  
  **Test 2b: EntityResponse Structure Preservation**
  - Call GET `/graph/entities?repository_id={id}`
  - Observe: Response has fields [id, label, name, file_path, start_line, end_line, return_type, parent_class]
  - Write property test: For all entity responses, assert all original fields are present with correct types
  - Verify test PASSES on unfixed code
  - _Requirements: 3.1, 3.5_
  
  **Test 2c: Graph Building Preservation**
  - Call POST `/repositories/{id}/reindex`
  - Observe: Returns graph_nodes_created > 0 and entities appear in Neo4j
  - Write test: Assert reindex endpoint successfully creates entities (this is the working workaround)
  - Verify test PASSES on unfixed code
  - _Requirements: 3.4_
  
  **Test 2d: Other Endpoints Preservation**
  - Call GET `/repositories`, GET `/health`, GET `/repositories/{id}`
  - Observe: All return expected data structures
  - Write property tests: Assert non-graph endpoints return correct schemas
  - Verify tests PASS on unfixed code
  - _Requirements: 3.5_
  
  **Test 2e: Node Drag Behavior Preservation**
  - Render Knowledge Graph with existing code
  - Drag a node to new position
  - Observe: Node moves, force simulation responds
  - Write test: Assert node dragging still works after zoom is added
  - Verify test PASSES on unfixed code
  - _Requirements: 3.5_
  
  Mark task complete when tests are written, run, and passing on unfixed code

## Phase 3: Implementation

- [x] 3. Implement the three fixes

  - [x] 3.1 Add entity_type computed field to EntityResponse schema
    - Open `backend/schemas/graph.py`
    - Locate `EntityResponse` class
    - Add computed property: `entity_type` that returns `self.label.lower() if self.label else None`
    - Use `@property` decorator or Pydantic's `@computed_field` depending on Pydantic version
    - Ensure field is included in JSON serialization
    - Add docstring: "Lowercase entity type derived from label for frontend compatibility"
    - _Bug_Condition: isBugCondition(entity_response) where entity_response has 'label' but not 'entity_type'_
    - _Expected_Behavior: Entity response includes both 'label' (capitalized) and 'entity_type' (lowercase) fields_
    - _Preservation: Neo4j continues using capitalized labels; all other EntityResponse fields remain unchanged_
    - _Requirements: 2.1, 2.3, 3.1, 3.5_

  - [x] 3.2 Add cleanFilePath helper and clean paths in CodeExplorer
    - Open `frontend/src/pages/CodeExplorer.jsx`
    - Add helper function at top of file:
      ```javascript
      const cleanFilePath = (filePath) => {
        return filePath.replace(/^\/projects\/[^\/]+\//, '');
      };
      ```
    - In `loadFileTree` function (around line 60), apply cleaning before building tree:
      - Find where `file_path` is processed
      - Apply: `const cleanedPath = cleanFilePath(entity.file_path);`
      - Use `cleanedPath` for tree building
    - In `loadFileContent` function (around line 98), apply cleaning when filtering entities:
      - Apply same `cleanFilePath` to entity paths before matching
    - Test path cleaning transforms `/projects/SketchFill/src/file.py` → `src/file.py`
    - _Bug_Condition: isFilePathBug(file_path) where file_path starts with '/projects/' and contains duplicate repo name_
    - _Expected_Behavior: File tree displays clean paths without '/projects/' prefix or duplicate repo names_
    - _Preservation: Entity data from backend remains unchanged; only display transformation applied_
    - _Requirements: 2.2, 3.5_

  - [x] 3.3 Add D3 zoom/pan behavior to KnowledgeGraph
    - Open `frontend/src/pages/KnowledgeGraph.jsx`
    - Locate `useEffect` that creates D3 visualization (around line 100)
    - **Step 1**: Wrap visualization elements in container group
      - After creating SVG, add: `const g = svg.append('g');`
      - Change all subsequent `.append()` calls from `svg` to `g`
    - **Step 2**: Create and attach zoom behavior
      - Add before simulation setup:
        ```javascript
        const zoom = d3.zoom()
          .scaleExtent([0.1, 4])
          .on('zoom', (event) => {
            g.attr('transform', event.transform);
          });
        svg.call(zoom);
        ```
    - **Step 3**: Verify node drag still works
      - Ensure existing drag handlers remain attached to nodes
      - Zoom applies to SVG container, drag applies to individual nodes (no conflict)
    - Test zoom: Mouse wheel zooms in/out, dragging background pans view
    - _Bug_Condition: isGraphControlBug(graph) where graph has no D3 zoom behavior and many nodes_
    - _Expected_Behavior: Knowledge Graph SVG has zoom/pan controls; users can zoom with mouse wheel and pan by dragging_
    - _Preservation: Node dragging behavior continues working; force simulation remains unchanged_
    - _Requirements: 2.2, 3.5_

  - [x] 3.4 Verify bug condition exploration tests now pass
    - **Property 1: Expected Behavior** - Entity Schema and Display Fixes Work
    - **IMPORTANT**: Re-run the SAME tests from task 1 - do NOT write new tests
    - The tests from task 1 encode the expected behavior
    - When these tests pass, they confirm the expected behaviors are satisfied
    
    **Run Test 1a**: Schema Mismatch Test
    - Call GET `/graph/entities?repository_id={id}`
    - **EXPECTED**: Response includes `entity_type` field
    - **EXPECTED**: `entity_type === label.toLowerCase()` for all entities
    
    **Run Test 1b**: File Path Pollution Test
    - Load CodeExplorer file tree
    - **EXPECTED**: Paths do NOT contain `/projects/` prefix
    - **EXPECTED**: No duplicate repository names in tree
    
    **Run Test 1c**: Missing Graph Controls Test
    - Render Knowledge Graph
    - **EXPECTED**: D3 zoom behavior is attached
    - **EXPECTED**: Mouse wheel zooms, dragging pans
    
    **Run Test 1d**: Frontend Filter Test
    - Run `entities.filter(e => e.entity_type === 'class')`
    - **EXPECTED**: Returns classes with matching entity_type
    
    **EXPECTED OUTCOME**: All tests PASS (confirms all three bugs are fixed)
    - _Requirements: 2.1, 2.2, 2.3_

  - [x] 3.5 Verify preservation tests still pass
    - **Property 2: Preservation** - No Regressions Introduced
    - **IMPORTANT**: Re-run the SAME tests from task 2 - do NOT write new tests
    - Run all preservation tests from Phase 2
    
    **Run Test 2a**: Neo4j labels still capitalized
    **Run Test 2b**: EntityResponse structure preserved (plus new entity_type field)
    **Run Test 2c**: Reindex endpoint still works
    **Run Test 2d**: Other endpoints unchanged
    **Run Test 2e**: Node drag behavior still works
    
    **EXPECTED OUTCOME**: All tests PASS (confirms no regressions)
    - _Requirements: 3.1, 3.2, 3.3, 3.4, 3.5_

## Phase 4: Final Validation

- [x] 4. Checkpoint - Ensure all tests pass and perform manual verification
  - Run all automated tests (exploration + preservation)
  - Verify all tests pass
  - **Manual UI Verification**:
    - Load CodeExplorer: Classes and functions panels show entities (not empty)
    - Verify file tree shows clean paths: `SketchFill/src/...` (not `SketchFill/projects/SketchFill/...`)
    - Load Knowledge Graph: Nodes appear, colored correctly
    - Test zoom: Mouse wheel zooms in/out smoothly
    - Test pan: Dragging background pans the view
    - Test node drag: Individual nodes still draggable
  - If any issues arise, document and ask user for guidance
