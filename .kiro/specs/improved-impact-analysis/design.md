# Design: Improved Impact Analysis Entity Selection

## Overview

This document covers two related concerns:

1. **Bug fix**: The Impact Analysis page always shows 0 results despite Neo4j containing 1999 CALLS relationships. Root cause identified and fix designed.
2. **UX improvement**: Replace the single flat dropdown with a two-stage entity selector (source → related targets), with grouped options and inline search/filter.

---

## Root Cause: Empty Results Bug

### Diagnosis

The frontend reads `response.context.callers`, `response.context.callees`, and `response.context.related` from the `analyzeChangeImpact` API response. **This path does not exist.**

Tracing the full stack:

```
ImpactAnalysis.jsx
  → analyzeChangeImpact(entityId, 3, 15, repositoryId)
      → POST /explain/{entity_id}/change-impact
          → ExplanationService.analyze_change_impact()
              → ExplanationService.explain()
                  → returns ExplanationResult
          → ExplanationResponse.from_explanation_result()
              → { entity_id, entity_name, entity_type, explanation, query, sources, model, grounded }
```

`ExplanationResponse` has no `context` field. `sources` is a flat list of `SourceReferenceResponse` objects (each with `source`, `entity_id`, `entity_name`, `entity_type`, `file_path`, `score`, `chunk_id`) — it conflates graph entities and vector chunks without the caller/callee distinction.

In `ImpactAnalysis.jsx`:
```js
const directCallers = response.context?.callers?.map(...) || [];  // always []
const callees = response.context?.callees?.map(...) || [];         // always []
const related = response.context?.related?.map(...) || [];         // always []
```

`response.context` is always `undefined`, so all three arrays are always empty — regardless of what Neo4j contains.

### Fix Design

The fix has two parts that work together:

**Part A — Backend: Add `context` to `ExplanationResponse`**

Add a new `CodeContextResponse` embedded in `ExplanationResponse`. The `ExplanationService` already retrieves a `CodeContext` (with populated `callers`, `callees`, `related_entities`) during graph retrieval in step 1 of `explain()`. We just need to carry that context through to the response schema.

Changes:
- `ExplanationService.explain()`: store the `CodeContext` on `ExplanationResult`
- `ExplanationResult` dataclass: add a `context: Optional[CodeContext]` field
- `ExplanationResponse` schema: add a `context: Optional[CodeContextPayload]` field
- `CodeContextPayload` (new Pydantic model): mirrors `CodeContext.to_dict()` structure

```python
# analyzer/rag/explanation_service.py
@dataclass
class ExplanationResult:
    entity_id: Optional[str]
    entity_name: Optional[str]
    entity_type: Optional[str]
    explanation: str
    query: str
    sources: List[SourceReference] = field(default_factory=list)
    model: str = ""
    grounded: bool = True
    context: Optional[Any] = None  # CodeContext instance
```

```python
# backend/schemas/explanation.py
class EntitySummary(BaseModel):
    id: str
    name: Optional[str]
    label: Optional[str]
    file_path: Optional[str]

class CodeContextPayload(BaseModel):
    callers: List[EntitySummary] = []
    callees: List[EntitySummary] = []
    related: List[EntitySummary] = []

class ExplanationResponse(BaseModel):
    # ... existing fields ...
    context: Optional[CodeContextPayload] = None
```

The `from_explanation_result` classmethod maps `result.context` (a `CodeContext`) to `CodeContextPayload` using `CodeContext.to_dict()`.

**Part B — Frontend: Fix the response mapping**

Update `ImpactAnalysis.jsx` to read from `response.context` (which now exists):

```js
// Before (broken):
const directCallers = response.context?.callers?.map(e => ({...})) || [];

// After (correct — same path, now actually populated):
const directCallers = (response.context?.callers ?? []).map(e => ({
  name: e.name, file: e.file_path, id: e.id,
}));
```

The field names on `EntitySummary` match what the JSX already expects (`name`, `file_path`, `id`), so no further changes to the rendering logic are needed.

---

## Architecture: Two-Stage Entity Selection

### Component Structure

```
ImpactAnalysis (page)
├── EntitySelectorBar
│   ├── SourceEntitySelect     ← dropdown 1: all entities, grouped by file
│   │   └── EntityFilterInput  ← inline search within the dropdown
│   └── TargetEntitySelect     ← dropdown 2: callers + callees of source
│       └── EntityFilterInput
└── ImpactResults              ← existing results panel (unchanged)
```

### Data Flow

```
1. Page mounts → GET /graph/entities?repository_id=X
   → populate SourceEntitySelect (all entities)

2. User selects source entity S
   → GET /graph/entity/{S}/callers  (direct callers)
   → GET /graph/entity/{S}/callees  (direct callees)
   → merge results → populate TargetEntitySelect, grouped by Callers / Callees
   → if both lists empty: show "No related entities — showing all" fallback (all entities)

3. User selects target entity T (or no target = analyze S alone)
   → POST /explain/{T}/change-impact   (T is the subject being analyzed for impact)
   → render results

4. Source or repo changes → reset both dropdowns
```

### Why T (target) is the change-impact subject

The semantic of the existing `analyzeChangeImpact` call is: "if *this entity* were modified, what breaks?" The two-stage UI answers: "I'm working on X (source), here are the things it connects to — pick which one you care about changing." The second dropdown makes the actual subject explicit.

### API Calls Required

| Action | Endpoint | Already Exists? |
|---|---|---|
| Load all entities | `GET /graph/entities?repository_id=X` | ✅ Yes |
| Load callers of source | `GET /graph/entity/{id}/callers` | ✅ Yes |
| Load callees of source | `GET /graph/entity/{id}/callees` | ✅ Yes |
| Run impact analysis | `POST /explain/{id}/change-impact` | ✅ Yes (after bug fix) |

No new backend endpoints are needed for the UX improvement.

---

## Component Design

### SourceEntitySelect

Groups all entities by `file_path` using `<optgroup>` for navigability:

```jsx
<select>
  <optgroup label="src/services/payment.py">
    <option value="id-1">⚙ process_payment [Function]</option>
    <option value="id-2">⚙ PaymentService [Class]</option>
    <option value="id-3">  ↳ PaymentService.validate [Method]</option>
  </optgroup>
  <optgroup label="src/models/order.py">
    ...
  </optgroup>
</select>
```

### Entity Label Format

The `formatEntityLabel(entity)` utility produces a readable label:

```js
// Function: "process_payment [payment.py]"
// Method:   "PaymentService.validate [payment.py]"
// Class:    "PaymentService [payment.py]  (Class)"

function formatEntityLabel(entity) {
  const fileName = entity.file_path?.split('/').pop() ?? '';
  const typeTag = entity.label === 'Class' ? ' (Class)' : '';
  const prefix = entity.label === 'Method' && entity.parent_class
    ? `${entity.parent_class}.`
    : '';
  return `${prefix}${entity.name}${typeTag}${fileName ? ` [${fileName}]` : ''}`;
}
```

Full path shown in `title` attribute for hover tooltip. Paths are trimmed of `/projects/{repo}/` prefix via the existing `cleanFilePath` helper.

### TargetEntitySelect

Populated after source selection. Uses two `<optgroup>` labels:

```jsx
<select>
  <optgroup label="Callers (entities that call this)">
    <option value="id-5">handleRequest [router.py]</option>
  </optgroup>
  <optgroup label="Callees (entities this calls)">
    <option value="id-9">validate_schema [validators.py]</option>
  </optgroup>
</select>
```

Fallback when both lists are empty:

```jsx
<select>
  <option disabled value="">— No related entities —</option>
  {/* all entities shown as fallback optgroup */}
  <optgroup label="All entities (no relationships found)">
    {allEntities.map(...)}
  </optgroup>
</select>
```

### EntityFilterInput

An `<input type="text">` rendered above each `<select>` that filters `displayedEntities` client-side. Matching is case-insensitive substring against both `entity.name` and `entity.file_path`.

```js
const filtered = entities.filter(e =>
  !filter ||
  e.name?.toLowerCase().includes(filter.toLowerCase()) ||
  e.file_path?.toLowerCase().includes(filter.toLowerCase())
);
```

The filter does not make any API calls — it operates on the already-loaded list.

---

## State Model

```js
// ImpactAnalysis component state
{
  // Source dropdown
  allEntities: [],          // from GET /graph/entities
  loadingEntities: false,
  sourceEntityId: '',
  sourceFilter: '',

  // Target dropdown
  relatedEntities: {        // callers + callees of sourceEntityId
    callers: [],
    callees: [],
  },
  loadingRelated: false,
  targetEntityId: '',
  targetFilter: '',

  // Results
  analysisResult: null,
  loadingAnalysis: false,
  error: null,
}
```

State transitions:

- `selectedRepositoryId` changes → reset everything
- `sourceEntityId` changes → fetch callers/callees → populate `relatedEntities` → auto-select first target → trigger analysis
- `targetEntityId` changes → trigger analysis

---

## Error Handling

| Scenario | Behavior |
|---|---|
| Entity list load fails | Show error banner, both dropdowns disabled |
| Callers/callees fetch fails | Log warning, show fallback "all entities" in target dropdown |
| Impact analysis fails | Show inline error, preserve entity selections |
| Entity has no callers/callees | Target dropdown shows fallback with all entities |

---

## Files to Change

### Backend

| File | Change |
|---|---|
| `analyzer/rag/explanation_service.py` | Add `context: Optional[CodeContext]` to `ExplanationResult`; store `graph_context` on the result |
| `backend/schemas/explanation.py` | Add `EntitySummary`, `CodeContextPayload` models; add `context` field to `ExplanationResponse`; update `from_explanation_result` |

### Frontend

| File | Change |
|---|---|
| `frontend/src/pages/ImpactAnalysis.jsx` | Full rewrite of component state and JSX; add two-stage selector; fix `response.context` mapping |
| `frontend/src/pages/ImpactAnalysis.css` | Add styles for two-selector bar, filter inputs, optgroup styling, loading states |

No new API endpoints, no new backend services, no database schema changes.

---

## Correctness Properties

*A property is a characteristic or behavior that should hold true across all valid executions of a system — essentially, a formal statement about what the system should do. Properties serve as the bridge between human-readable specifications and machine-verifiable correctness guarantees.*

### Property 1: Entity list completeness

*For any* list of entities returned by `GET /graph/entities`, every entity in that list SHALL appear as a selectable `<option>` element in the source entity dropdown.

**Validates: Requirements 1.3**

---

### Property 2: Target dropdown reflects graph relationships

*For any* source entity with N callers and M callees (N + M > 0), after source selection the target dropdown SHALL contain exactly those N + M entities, each placed under the correct optgroup (Callers / Callees).

**Validates: Requirements 2.1, 2.4**

---

### Property 3: Impact analysis response includes context

*For any* entity that has at least one outgoing or incoming CALLS relationship in Neo4j, the `POST /explain/{entity_id}/change-impact` response SHALL include a non-empty `context.callers` or `context.callees` list.

**Validates: Requirements 4.5**

---

### Property 4: Filter narrows then clear restores

*For any* entity list and any non-empty filter string, applying the filter then clearing it SHALL restore the full original entity list. Additionally, while the filter is active, every displayed entity SHALL contain the filter string in its `name` or `file_path`.

**Validates: Requirements 6.2, 6.3, 6.5**

---

### Property 5: Entity label encodes name, file, and type

*For any* entity with a `name` and `file_path`, the formatted label string SHALL contain the entity name, the filename (last path segment), and — for Class entities — the type indicator "(Class)"; for Method entities the label SHALL be prefixed with `{parent_class}.` when `parent_class` is set.

**Validates: Requirements 7.1, 7.2, 7.3**

---

### Property 6: File paths are relativized

*For any* `file_path` string starting with `/projects/{repo}/`, the displayed path in the UI SHALL strip that prefix and show only the project-relative portion.

**Validates: Requirements 7.4**

---

### Property 7: Analysis results render all four sections

*For any* non-null `analysisResult`, the rendered page SHALL contain non-null sections for direct callers, dependencies (callees), related code, and affected files — even when those sections are empty (showing the appropriate empty-state message).

**Validates: Requirements 3.5**
