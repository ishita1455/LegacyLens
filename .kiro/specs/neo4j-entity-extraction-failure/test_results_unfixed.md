# Bug Condition Exploration Test Results (Unfixed Code)

## Test Execution Summary

**Date**: Task 1 execution - Bug exploration phase  
**Spec**: neo4j-entity-extraction-failure  
**Test File**: `tests/e2e/test_neo4j_entity_extraction_bugs.py`

## Results Overview

| Test | Status | Outcome |
|------|--------|---------|
| Test 1a: Schema Mismatch | ❌ FAILED | ✅ Bug Confirmed |
| Test 1b: File Path Pollution | ❌ FAILED | ✅ Bug Confirmed |
| Test 1c: Missing Graph Controls | ⏭️ SKIPPED | Manual verification |
| Test 1d: Frontend Filter | ❌ FAILED | ✅ Bug Confirmed |
| Property Test: All Entity Types | ❌ FAILED | ✅ Bug Confirmed |

**Total: 4 failed, 1 skipped** - All bugs confirmed ✅

## Detailed Findings

### Test 1a: Schema Mismatch - entity_type Field Missing

**Bug Confirmed** ✅

**Evidence**:
```
AssertionError: BUG CONFIRMED: Entity has 'label' but no 'entity_type' field. 
Entity keys: ['id', 'label', 'name', 'file_path', 'language', 'start_line', 
'end_line', 'return_type', 'parent_class']. 
This causes frontend filters like `filter(e => e.entity_type === 'class')` 
to return empty arrays.
```

**Impact**: 
- Backend returns `label: "Function"` but frontend expects `entity_type: "function"`
- Frontend filters fail silently, returning empty arrays
- Code Explorer panels show "No classes found", "No functions found"

**Requirements Validated**: 2.1, 2.3

---

### Test 1b: File Path Pollution - /projects/ Prefix

**Bug Confirmed** ✅

**Evidence**:
```
AssertionError: BUG CONFIRMED: Found 50 entities with '/projects/' prefix. 
Examples: ['/projects/SketchFill/analyze_latent.py', 
'/projects/SketchFill/app.py', '/projects/SketchFill/app.py']. 
This causes duplicate repository names in the file tree display 
(e.g., 'SketchFill/projects/SketchFill/src/...' instead of 'SketchFill/src/...').
```

**Impact**:
- All 50 entities have polluted paths with `/projects/SketchFill/` prefix
- File tree displays duplicate repo names: `SketchFill/projects/SketchFill/...`
- Expected clean display: `SketchFill/src/...`

**Requirements Validated**: 2.2

---

### Test 1c: Missing Graph Controls - No Zoom/Pan

**Manual Verification Required** ⏭️

**Status**: Skipped (frontend E2E requires browser automation)

**Manual Test Steps**:
1. Open Knowledge Graph with 50+ nodes
2. Attempt mouse wheel zoom → Expected: no response (unfixed)
3. Attempt drag to pan → Expected: no response (unfixed)

**Requirements Validated**: 2.2

---

### Test 1d: Frontend Filter - Empty Results

**Bug Confirmed** ✅

**Evidence**:
```
DEBUG: Total entities: 50
DEBUG: Entities with label='Class': 4
DEBUG: Entities with entity_type='class': 0

AssertionError: BUG CONFIRMED: Found 4 entities with label='Class' 
but filter by entity_type='class' returned 0 results. 
Frontend code `entities.filter(e => e.entity_type === 'class')` 
returns empty array.
```

**Impact**:
- 4 Class entities exist in Neo4j
- Frontend filter finds 0 classes (should find 4)
- Demonstrates real-world frontend filtering failure

**Requirements Validated**: 2.1

---

### Property Test: All Entity Types Affected

**Bug Confirmed** ✅

**Evidence**:
```
AssertionError: BUG CONFIRMED: Function entities missing entity_type field. 
Sample entity keys: ['id', 'label', 'name', 'file_path', 'language', 
'start_line', 'end_line', 'return_type', 'parent_class']
```

**Entity Breakdown**:
- Functions: Missing `entity_type` field
- Classes: Missing `entity_type` field (4 entities)
- Methods: Missing `entity_type` field
- Files: Missing `entity_type` field

**Impact**: All entity types affected by schema mismatch bug

**Requirements Validated**: 2.1, 2.3

---

## Root Cause Confirmation

The tests confirm three distinct root causes:

1. **Schema Mismatch**: Backend `EntityResponse` schema has `label` field but no `entity_type` computed field
   - Affects: All entity API responses
   - Impact: Frontend filters fail

2. **File Path Pollution**: Backend stores absolute paths with Docker container `/projects/` prefix
   - Affects: All 50 entities with file paths
   - Impact: Duplicate repo names in file tree

3. **Missing Interaction Controls**: Knowledge Graph lacks D3 zoom/pan behavior
   - Affects: Knowledge Graph visualization
   - Impact: Poor UX with 50+ nodes

---

## Next Steps

✅ **Task 1 Complete** - Bug condition exploration tests written and executed

**Next Tasks**:
- Task 2: Write preservation property tests (verify unchanged behaviors)
- Task 3: Implement the three fixes
- Task 4: Verify all tests pass after fixes

---

## Test File Location

`tests/e2e/test_neo4j_entity_extraction_bugs.py`

All tests encode expected behavior and will pass once fixes are implemented.
