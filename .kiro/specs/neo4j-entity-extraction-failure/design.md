# Neo4j Entity Extraction Failure Bugfix Design

## Overview

This bug affects the display of 50+ successfully-indexed entities in the frontend UI. The entities exist in Neo4j with correct data, but three issues prevent them from displaying:

1. **Schema Mismatch**: Backend returns `label` field while frontend filters by `entity_type` field
2. **File Path Pollution**: Entity file paths contain `/projects/SketchFill/` prefix that duplicates the repository name in the UI tree
3. **Missing Graph Interaction**: Knowledge Graph lacks zoom/pan controls, making navigation difficult

The fix strategy is minimal and surgical: add a computed `entity_type` field that maps from `label.lower()`, clean file paths at display time, and add D3 zoom behavior to the graph visualization.

## Glossary

- **Bug_Condition (C)**: The condition that triggers the bug - when frontend queries entities and filters by `entity_type` field that doesn't exist in the response
- **Property (P)**: The desired behavior when entities are queried - frontend receives both `label` and `entity_type` fields, with `entity_type` = `label.lower()`
- **Preservation**: All existing Neo4j entity creation, storage, and retrieval logic must remain unchanged. Graph building during indexing must continue working.
- **EntityResponse**: The Pydantic schema in `backend/schemas/graph.py` that serializes graph entities for API responses
- **label**: The Neo4j node label field (capitalized: 'Class', 'Function', 'Method', 'File', 'Repository')
- **entity_type**: The computed field that frontend expects (lowercase: 'class', 'function', 'method', 'file')
- **file_path**: The absolute path stored in Neo4j that may contain unwanted `/projects/{repo}/` prefix
- **D3 zoom behavior**: D3.js zoom and pan controls for SVG visualizations

## Bug Details

### Bug Condition

The bug manifests when the frontend calls `/graph/entities` and attempts to filter entities by `entity_type`. The backend returns entities with a `label` field (capitalized) but no `entity_type` field, causing all frontend filters to return empty arrays.

**Formal Specification:**
```
FUNCTION isBugCondition(entity_response)
  INPUT: entity_response of type EntityResponse (JSON object from API)
  OUTPUT: boolean
  
  RETURN entity_response.hasOwnProperty('label')
         AND NOT entity_response.hasOwnProperty('entity_type')
         AND frontend_code_filters_by_entity_type(entity_response)
END FUNCTION
```

**Secondary Bug - File Path Pollution:**
```
FUNCTION isFilePathBug(file_path)
  INPUT: file_path of type string
  OUTPUT: boolean
  
  RETURN file_path.startsWith('/projects/')
         AND file_path.contains(duplicate_repository_name)
END FUNCTION
```

**Tertiary Bug - Missing Graph Controls:**
```
FUNCTION isGraphControlBug(knowledge_graph_component)
  INPUT: knowledge_graph_component of type React Component
  OUTPUT: boolean
  
  RETURN NOT has_d3_zoom_behavior(knowledge_graph_component.svg)
         AND graph_has_many_nodes(>10)
END FUNCTION
```

### Examples

**Schema Mismatch:**
- Backend returns: `{ "id": "abc123", "label": "Class", "name": "UserService", ... }`
- Frontend filters: `entities.filter(e => e.entity_type === 'class')` → returns `[]` (empty)
- Expected: Frontend receives `entity_type: "class"` and filter returns matching entities

**File Path Pollution:**
- Backend returns: `file_path: "/projects/SketchFill/src/analyzer/graph/builder.py"`
- Frontend displays: `SketchFill/projects/SketchFill/src/analyzer/graph/builder.py` (duplicate)
- Expected: `SketchFill/src/analyzer/graph/builder.py` (clean path)

**Missing Graph Controls:**
- Current: User cannot zoom in/out or pan the Knowledge Graph SVG
- Expected: User can use mouse wheel to zoom and drag to pan the graph

## Expected Behavior

### Preservation Requirements

**Unchanged Behaviors:**
- Neo4j entity storage must continue using `label` field (capitalized) as the node label
- Graph building logic during indexing must remain unchanged
- All Cypher queries that use node labels must continue to work
- Entity retrieval from Neo4j must continue to use existing query patterns
- The `from_graph_entity` classmethod must continue building EntityResponse from GraphEntity dataclass
- All other API endpoints must continue to work with no schema changes

**Scope:**
All code that does NOT involve the EntityResponse serialization or frontend entity filtering should be completely unaffected by this fix. This includes:
- Graph building pipeline in `analyzer/graph/builder.py`
- Neo4j client and queries in `analyzer/graph/neo4j_client.py`
- All entity extraction logic in `analyzer/extraction/` modules
- Repository indexing endpoints
- All non-graph API endpoints

## Hypothesized Root Cause

Based on the bug description and code analysis, the root causes are:

1. **Schema Evolution Without Frontend Update**: The backend schema was designed with `label` field matching Neo4j terminology, but the frontend was written expecting `entity_type`. This mismatch went unnoticed because the graph was empty during initial development.

2. **Absolute Path Storage Without Normalization**: The indexing pipeline stores absolute file paths as-is from the filesystem, including `/projects/` mount prefix from Docker container environment. The frontend tree builder doesn't strip this prefix, causing duplicate repository names.

3. **Basic D3 Visualization Without Interaction Controls**: The Knowledge Graph component was implemented with basic D3 force simulation but without zoom/pan behavior, which is essential for graphs with more than a few nodes.

## Correctness Properties

Property 1: Bug Condition - Entity Type Field Availability

_For any_ API response from `/graph/entities` endpoint where entities have a `label` field, each EntityResponse object SHALL also include an `entity_type` field computed as `label.lower()`, enabling frontend filters like `filter(e => e.entity_type === 'class')` to return matching entities.

**Validates: Requirements 2.1, 2.3**

Property 2: Bug Condition - File Path Cleaning

_For any_ file path displayed in the Code Explorer file tree, the path SHALL be cleaned to remove `/projects/` prefix and duplicate repository names, presenting a clean hierarchical structure starting from the repository root.

**Validates: Requirements 2.2**

Property 3: Bug Condition - Graph Zoom/Pan Behavior

_For any_ Knowledge Graph visualization with more than 0 nodes, the SVG SHALL have D3 zoom behavior attached, allowing users to zoom with mouse wheel and pan by dragging the background.

**Validates: Requirements 2.2**

Property 4: Preservation - Neo4j Label Field

_For any_ entity stored in or retrieved from Neo4j, the node label field SHALL remain unchanged as capitalized strings ('Class', 'Function', 'Method', 'File', 'Repository'), preserving all existing Cypher queries and graph building logic.

**Validates: Requirements 3.1, 3.2, 3.3, 3.4, 3.5**

Property 5: Preservation - EntityResponse Structure

_For any_ entity serialization, all existing EntityResponse fields (id, label, name, file_path, language, start_line, end_line, return_type, parent_class) SHALL continue to be populated exactly as before, preserving API compatibility.

**Validates: Requirements 3.1, 3.5**

## Fix Implementation

### Changes Required

Based on the root cause analysis, three minimal changes are required:

**File 1**: `backend/schemas/graph.py`

**Class**: `EntityResponse`

**Specific Changes**:
1. **Add Computed Field**: Add `entity_type` property that returns `self.label.lower()` if label exists, else `None`
   - Use Pydantic's `@computed_field` decorator or define as a property
   - Ensure it's included in JSON serialization
   - Implementation: `entity_type: str = Field(..., description="Lowercase entity type derived from label")`

2. **Update from_graph_entity Method**: Ensure the computed field is automatically included when building from GraphEntity
   - No explicit code needed if using `@computed_field`
   - Verify JSON schema includes the new field

**File 2**: `frontend/src/pages/CodeExplorer.jsx`

**Function**: `loadFileTree` and file path handling

**Specific Changes**:
1. **Clean File Paths in Tree Building**: Before splitting path into tree structure (around line 60)
   - Strip `/projects/` prefix: `filePath.replace(/^\/projects\/[^\/]+\//, '')`
   - Example: `/projects/SketchFill/src/file.py` → `src/file.py`
   - Apply cleaning consistently to all file_path references

2. **Clean File Paths in Entity Filtering**: In `loadFileContent` function (around line 98)
   - Apply same path cleaning when filtering entities by file_path
   - Ensure cleaned paths match for correct entity association

**File 3**: `frontend/src/pages/KnowledgeGraph.jsx`

**Component**: SVG visualization setup

**Specific Changes**:
1. **Add D3 Zoom Behavior**: In the `useEffect` that creates the D3 visualization (around line 100)
   - Create zoom behavior: `const zoom = d3.zoom().scaleExtent([0.1, 4]).on('zoom', handleZoom)`
   - Apply to SVG: `svg.call(zoom)`
   - Define zoom handler to transform the container group: `function handleZoom(event) { g.attr('transform', event.transform); }`
   - Wrap all visualization elements (links, nodes) in a container group `<g>`

2. **Preserve Drag Behavior**: Ensure node dragging still works alongside zoom
   - Keep existing drag handlers on nodes
   - D3 zoom applies to SVG, drag applies to individual nodes (no conflict)

### Implementation Notes

**Backend Change**:
```python
# In EntityResponse class
@property
def entity_type(self) -> Optional[str]:
    """Lowercase entity type derived from label for frontend compatibility."""
    return self.label.lower() if self.label else None
```

Or using Pydantic v2:
```python
from pydantic import computed_field

@computed_field
@property
def entity_type(self) -> Optional[str]:
    """Lowercase entity type derived from label for frontend compatibility."""
    return self.label.lower() if self.label else None
```

**Frontend Path Cleaning**:
```javascript
// Helper function to clean file paths
const cleanFilePath = (filePath) => {
  return filePath.replace(/^\/projects\/[^\/]+\//, '');
};

// Apply when building tree and filtering entities
const cleanedPath = cleanFilePath(entity.file_path);
```

**Frontend Zoom Behavior**:
```javascript
// Create container group for zoom transforms
const g = svg.append('g');

// Setup zoom behavior
const zoom = d3.zoom()
  .scaleExtent([0.1, 4])
  .on('zoom', (event) => {
    g.attr('transform', event.transform);
  });

svg.call(zoom);

// Attach all visualization elements to 'g' instead of 'svg'
const link = g.append('g').selectAll('line')...
const node = g.append('g').selectAll('g')...
```

## Testing Strategy

### Validation Approach

The testing strategy follows a two-phase approach: first, surface counterexamples that demonstrate the bugs on unfixed code, then verify the fixes work correctly and preserve existing behavior.

### Exploratory Bug Condition Checking

**Goal**: Surface counterexamples that demonstrate the schema mismatch, file path pollution, and missing zoom controls BEFORE implementing the fix. Confirm the root cause analysis.

**Test Plan**: 
1. Call `/graph/entities` endpoint and inspect response JSON - verify `entity_type` field is missing
2. Check CodeExplorer renders with duplicate repo names in file paths
3. Attempt to zoom/pan Knowledge Graph and observe no interaction
4. Run these observations on the UNFIXED code to document current failures

**Test Cases**:
1. **Schema Mismatch Test**: Call API and assert `entity_type` field is absent (will fail on unfixed code)
   - Request: `GET /graph/entities?repository_id={id}`
   - Assert: Response items have `label` but not `entity_type`
   - Expected counterexample: `{ "label": "Class", "entity_type": undefined }`

2. **File Path Pollution Test**: Load CodeExplorer and inspect rendered file tree (will show duplicates on unfixed code)
   - Action: Open CodeExplorer for SketchFill repository
   - Observe: File tree shows `SketchFill/projects/SketchFill/src/...`
   - Expected: Should show `SketchFill/src/...`

3. **Missing Zoom Test**: Open Knowledge Graph and attempt mouse wheel zoom (will fail on unfixed code)
   - Action: Open Knowledge Graph with 50 nodes
   - Try: Mouse wheel scroll and background drag
   - Expected counterexample: No zoom/pan response

4. **Frontend Filter Test**: Run frontend filter on entities and observe empty array (will fail on unfixed code)
   - Code: `entities.filter(e => e.entity_type === 'class')`
   - Expected counterexample: Returns `[]` despite entities having `label: "Class"`

**Expected Counterexamples**:
- API responses lack `entity_type` field, causing frontend filters to return empty arrays
- File paths contain `/projects/SketchFill/` causing duplicate repo names in tree
- Knowledge Graph SVG has no zoom behavior attached
- Possible causes confirmed: schema mismatch (backend uses `label`, frontend expects `entity_type`), unclean paths, missing D3 zoom

### Fix Checking

**Goal**: Verify that for all inputs where the bug condition holds, the fixed code produces the expected behavior.

**Pseudocode:**
```
FOR ALL entity_response WHERE isBugCondition(entity_response) DO
  result := fetch_entities_from_fixed_backend(repository_id)
  ASSERT result.items[0].hasOwnProperty('entity_type')
  ASSERT result.items[0].entity_type === result.items[0].label.toLowerCase()
END FOR

FOR ALL file_path WHERE isFilePathBug(file_path) DO
  result := cleanFilePath(file_path)
  ASSERT NOT result.startsWith('/projects/')
  ASSERT NOT result.contains(duplicate_repository_name)
END FOR

FOR ALL knowledge_graph_svg WHERE isGraphControlBug(knowledge_graph_svg) DO
  result := render_fixed_knowledge_graph()
  ASSERT has_d3_zoom_behavior(result.svg)
  ASSERT can_zoom_with_mousewheel(result.svg)
  ASSERT can_pan_by_dragging(result.svg)
END FOR
```

### Preservation Checking

**Goal**: Verify that for all inputs where the bug condition does NOT hold, the fixed code produces the same result as the original code.

**Pseudocode:**
```
FOR ALL api_endpoint WHERE api_endpoint != '/graph/entities' DO
  ASSERT fixed_backend_response(api_endpoint) = original_backend_response(api_endpoint)
END FOR

FOR ALL neo4j_query IN existing_cypher_queries DO
  ASSERT fixed_neo4j_query(query) = original_neo4j_query(query)
END FOR

FOR ALL entity_field IN ['id', 'label', 'name', 'file_path', 'start_line', 'end_line'] DO
  ASSERT fixed_entity_response[entity_field] = original_entity_response[entity_field]
END FOR
```

**Testing Approach**: Property-based testing is recommended for preservation checking because:
- It generates many test cases automatically across the API surface
- It catches edge cases that manual unit tests might miss
- It provides strong guarantees that existing functionality is unchanged

**Test Plan**: Observe behavior on UNFIXED code first for non-affected endpoints, then write tests capturing that behavior.

**Test Cases**:
1. **API Compatibility Preservation**: Verify all EntityResponse fields remain unchanged except new `entity_type`
   - Test: Serialize entity before and after fix
   - Assert: All original fields have identical values
   
2. **Neo4j Label Preservation**: Verify Neo4j still stores and queries nodes with capitalized labels
   - Test: Run Cypher query `MATCH (n:Class) RETURN n.label`
   - Assert: Returns "Class" not "class"
   
3. **Graph Building Preservation**: Verify `/reindex` endpoint continues to work
   - Test: Call POST `/repositories/{id}/reindex`
   - Assert: Returns graph_nodes_created > 0 as before
   
4. **Other Endpoints Preservation**: Verify non-graph endpoints continue working
   - Test: Call GET `/repositories`, GET `/search`, POST `/explain`
   - Assert: All responses match pre-fix behavior

5. **Node Drag Preservation**: Verify Knowledge Graph node dragging still works after adding zoom
   - Test: Drag a node in the fixed graph
   - Assert: Node moves and simulation responds

### Unit Tests

**Backend:**
- Test EntityResponse serialization includes both `label` and `entity_type`
- Test `entity_type` is correctly computed as `label.lower()`
- Test `entity_type` returns None when `label` is None
- Test JSON schema includes `entity_type` field

**Frontend:**
- Test `cleanFilePath` helper removes `/projects/` prefix correctly
- Test file tree builder produces correct hierarchy with cleaned paths
- Test entity filtering by `entity_type === 'class'` returns expected entities
- Test D3 zoom behavior is attached to SVG element
- Test zoom handler transforms container group correctly

### Property-Based Tests

**Backend:**
- Generate random GraphEntity objects with various labels ('Class', 'Function', 'Method', 'File')
- Verify EntityResponse.from_graph_entity always produces matching `entity_type = label.lower()`
- Verify all original fields are preserved regardless of label value

**Frontend:**
- Generate random file paths with various prefixes (`/projects/RepoName/`, `/projects/Other/`, `/src/`)
- Verify cleanFilePath consistently removes `/projects/` prefix
- Verify cleaned paths produce correct tree structures without duplicates
- Generate random graph data with varying node counts (5, 50, 500 nodes)
- Verify zoom behavior scales correctly and maintains node relationships

### Integration Tests

**Full User Flow:**
1. **Index Repository** → Call POST `/repositories/{id}/index`
   - Verify: Entities created in Neo4j with capitalized labels
   
2. **Query Entities** → Call GET `/graph/entities`
   - Verify: Response includes both `label` and `entity_type` fields
   - Verify: `entity_type === label.toLowerCase()`
   
3. **Display in CodeExplorer** → Frontend loads entity list
   - Verify: Filter `entities.filter(e => e.entity_type === 'class')` returns expected classes
   - Verify: File tree displays clean paths without `/projects/` or duplicates
   - Verify: Classes and functions panels show correct counts
   
4. **Display in KnowledgeGraph** → Frontend renders graph visualization
   - Verify: Nodes appear with correct colors based on `entity_type`
   - Verify: Mouse wheel zooms in/out
   - Verify: Dragging background pans the view
   - Verify: Dragging individual nodes still works
   
5. **Verify Preservation** → Test existing features
   - Verify: POST `/repositories/{id}/reindex` still works
   - Verify: GET `/repositories` returns correct list
   - Verify: Semantic search includes entity context
