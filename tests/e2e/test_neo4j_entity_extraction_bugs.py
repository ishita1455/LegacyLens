"""
Bug Condition Exploration Tests for Neo4j Entity Extraction Failure

These tests document three bugs affecting entity display in the frontend:
1. Schema mismatch: Backend returns `label`, frontend expects `entity_type`
2. File path pollution: Paths contain `/projects/` prefix causing duplicates
3. Missing graph controls: Knowledge Graph lacks zoom/pan interaction

IMPORTANT: These tests are EXPECTED TO FAIL on unfixed code.
- Test failures confirm the bugs exist
- Test passes after fixes confirm expected behavior is restored

Spec: .kiro/specs/neo4j-entity-extraction-failure
Requirements: bugfix.md sections 1.1-2.4
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

# Add project root to path
HERE = Path(__file__).resolve()
LEGACYLENS_ROOT = HERE.parent.parent.parent
if str(LEGACYLENS_ROOT) not in sys.path:
    sys.path.insert(0, str(LEGACYLENS_ROOT))

# Import shared test fixtures and markers
from tests.e2e.conftest import backend_available, neo4j_available


# ---------------------------------------------------------------------------
# Test 1a: Schema Mismatch - API Response Missing entity_type Field
# ---------------------------------------------------------------------------


@pytest.mark.skipif(
    not os.environ.get("NEO4J_URI") or not os.environ.get("EMBEDDING_API_KEY"),
    reason="Neo4j and backend must be available for E2E bug tests",
)
def test_1a_schema_mismatch_entity_type_field_missing():
    """
    Test 1a: Schema Mismatch Test
    
    Bug Condition: Backend returns entities with `label` field but no `entity_type` field
    Expected Behavior: Each entity should have both `label` (capitalized) and `entity_type` (lowercase)
    
    CRITICAL: This test MUST FAIL on unfixed code - failure confirms bug exists
    
    Requirements: 2.1, 2.3
    """
    import requests
    
    # Call GET /graph/entities endpoint
    response = requests.get(
        "http://localhost:8000/graph/entities",
        params={"repository_id": None},  # Get all entities
        timeout=10,
    )
    
    assert response.status_code == 200, f"API call failed: {response.status_code}"
    
    data = response.json()
    assert "items" in data, "Response missing 'items' field"
    assert "count" in data, "Response missing 'count' field"
    
    # If there are entities, check schema
    if data["count"] > 0:
        entity = data["items"][0]
        
        # Document current state (will show 'label' exists)
        assert "label" in entity, "Entity missing 'label' field (unexpected)"
        
        # BUG: entity_type field is missing - this assertion WILL FAIL on unfixed code
        assert "entity_type" in entity, (
            f"BUG CONFIRMED: Entity has 'label' but no 'entity_type' field. "
            f"Entity keys: {list(entity.keys())}. "
            f"This causes frontend filters like `filter(e => e.entity_type === 'class')` "
            f"to return empty arrays."
        )
        
        # BUG: entity_type should match label.lower() - this WILL FAIL on unfixed code
        expected_entity_type = entity["label"].lower()
        actual_entity_type = entity.get("entity_type")
        assert actual_entity_type == expected_entity_type, (
            f"BUG CONFIRMED: entity_type='{actual_entity_type}' does not match "
            f"label.lower()='{expected_entity_type}'"
        )
    else:
        pytest.skip("No entities in database - cannot test schema mismatch")


# ---------------------------------------------------------------------------
# Test 1b: File Path Pollution - Duplicate Repository Names
# ---------------------------------------------------------------------------


@pytest.mark.skipif(
    not os.environ.get("NEO4J_URI") or not os.environ.get("EMBEDDING_API_KEY"),
    reason="Neo4j and backend must be available for E2E bug tests",
)
def test_1b_file_path_pollution_projects_prefix():
    """
    Test 1b: File Path Pollution Test
    
    Bug Condition: File paths contain `/projects/` prefix causing duplicate repo names in tree
    Expected Behavior: File paths should be clean without `/projects/` prefix
    
    CRITICAL: This test MUST FAIL on unfixed code - failure confirms bug exists
    
    Requirements: 2.2
    """
    import requests
    
    # Call GET /graph/entities endpoint to get file entities
    response = requests.get(
        "http://localhost:8000/graph/entities",
        params={"repository_id": None},
        timeout=10,
    )
    
    assert response.status_code == 200, f"API call failed: {response.status_code}"
    
    data = response.json()
    
    # Find entities with file_path
    entities_with_paths = [
        e for e in data["items"] 
        if e.get("file_path") is not None
    ]
    
    if not entities_with_paths:
        pytest.skip("No entities with file_path found - cannot test path pollution")
    
    # Check for /projects/ prefix pollution
    polluted_paths = [
        e for e in entities_with_paths
        if e["file_path"].startswith("/projects/")
    ]
    
    # BUG: Paths should NOT contain /projects/ prefix - this WILL FAIL on unfixed code
    assert len(polluted_paths) == 0, (
        f"BUG CONFIRMED: Found {len(polluted_paths)} entities with '/projects/' prefix. "
        f"Examples: {[e['file_path'] for e in polluted_paths[:3]]}. "
        f"This causes duplicate repository names in the file tree display "
        f"(e.g., 'SketchFill/projects/SketchFill/src/...' instead of 'SketchFill/src/...')."
    )
    
    # Additional check: paths should not have duplicate repo names
    # This is harder to test without knowing repo name, but we can check for obvious patterns
    for entity in entities_with_paths[:10]:  # Check first 10
        path = entity["file_path"]
        # Split path and check for duplicate segments
        segments = path.split("/")
        # Remove empty segments
        segments = [s for s in segments if s]
        # Check if any segment appears twice consecutively (after 'projects')
        if "projects" in segments:
            projects_idx = segments.index("projects")
            if projects_idx + 1 < len(segments) - 1:
                potential_repo = segments[projects_idx + 1]
                remaining = segments[projects_idx + 2:]
                assert potential_repo not in remaining, (
                    f"BUG CONFIRMED: Duplicate repository name in path: {path}. "
                    f"Segment '{potential_repo}' appears after '/projects/' and again later."
                )


# ---------------------------------------------------------------------------
# Test 1c: Missing Graph Controls - No Zoom/Pan Behavior
# ---------------------------------------------------------------------------


@pytest.mark.skipif(
    not os.environ.get("NEO4J_URI") or not os.environ.get("EMBEDDING_API_KEY"),
    reason="Frontend E2E requires full stack",
)
def test_1c_missing_graph_controls_no_zoom_behavior():
    """
    Test 1c: Missing Graph Controls Test
    
    Bug Condition: Knowledge Graph SVG has no D3 zoom behavior attached
    Expected Behavior: SVG should have zoom/pan controls for user interaction
    
    CRITICAL: This test documents expected behavior - implementation requires manual verification
    
    Note: This is a frontend behavior test that requires:
    - Selenium/Playwright for browser automation
    - Frontend server running
    - D3.js behavior inspection
    
    For now, this test documents the expected behavior and serves as a TODO marker.
    Actual verification should be done manually:
    1. Open Knowledge Graph with 50+ nodes
    2. Attempt mouse wheel zoom (should work after fix)
    3. Attempt drag to pan background (should work after fix)
    
    Requirements: 2.2
    """
    pytest.skip(
        "Frontend E2E test requires browser automation. "
        "Manual verification: Open Knowledge Graph, attempt zoom/pan. "
        "Expected: Mouse wheel zooms, drag pans view. "
        "Current (unfixed): No zoom/pan interaction."
    )


# ---------------------------------------------------------------------------
# Test 1d: Frontend Filter - Empty Results Due to Missing entity_type
# ---------------------------------------------------------------------------


@pytest.mark.skipif(
    not os.environ.get("NEO4J_URI") or not os.environ.get("EMBEDDING_API_KEY"),
    reason="Neo4j and backend must be available for E2E bug tests",
)
def test_1d_frontend_filter_empty_results():
    """
    Test 1d: Frontend Filter Test
    
    Bug Condition: Frontend filter by entity_type returns empty array
    Expected Behavior: Filter should return matching entities
    
    CRITICAL: This test simulates frontend filtering logic - WILL FAIL on unfixed code
    
    Requirements: 2.1
    """
    import requests
    
    # Call GET /graph/entities endpoint
    response = requests.get(
        "http://localhost:8000/graph/entities",
        params={"repository_id": None},
        timeout=10,
    )
    
    assert response.status_code == 200, f"API call failed: {response.status_code}"
    
    data = response.json()
    entities = data["items"]
    
    if len(entities) == 0:
        pytest.skip("No entities in database - cannot test filtering")
    
    # Simulate frontend filter: entities.filter(e => e.entity_type === 'class')
    classes_by_entity_type = [
        e for e in entities 
        if e.get("entity_type") == "class"
    ]
    
    # Count entities that have label='Class' (should exist in unfixed code)
    classes_by_label = [
        e for e in entities
        if e.get("label") == "Class"
    ]
    
    # Document the mismatch
    print(f"\nDEBUG: Total entities: {len(entities)}")
    print(f"DEBUG: Entities with label='Class': {len(classes_by_label)}")
    print(f"DEBUG: Entities with entity_type='class': {len(classes_by_entity_type)}")
    
    # If there are Class entities by label, filtering by entity_type should also work
    if len(classes_by_label) > 0:
        # BUG: Filter by entity_type returns empty - this WILL FAIL on unfixed code
        assert len(classes_by_entity_type) > 0, (
            f"BUG CONFIRMED: Found {len(classes_by_label)} entities with label='Class' "
            f"but filter by entity_type='class' returned 0 results. "
            f"Frontend code `entities.filter(e => e.entity_type === 'class')` returns empty array. "
            f"First Class entity keys: {list(classes_by_label[0].keys())}"
        )
        
        # Verify counts match after fix
        assert len(classes_by_entity_type) == len(classes_by_label), (
            f"Entity count mismatch: {len(classes_by_entity_type)} by entity_type "
            f"vs {len(classes_by_label)} by label"
        )
    else:
        pytest.skip("No Class entities in database - cannot test class filtering")


# ---------------------------------------------------------------------------
# Additional Property Test: Verify All Entity Types Affected
# ---------------------------------------------------------------------------


@pytest.mark.skipif(
    not os.environ.get("NEO4J_URI") or not os.environ.get("EMBEDDING_API_KEY"),
    reason="Neo4j and backend must be available for E2E bug tests",
)
def test_entity_type_field_missing_all_entity_types():
    """
    Property Test: All entity types (Class, Function, Method, File) affected by schema bug
    
    This test verifies the bug affects all entity types consistently.
    
    Requirements: 2.1, 2.3
    """
    import requests
    
    response = requests.get(
        "http://localhost:8000/graph/entities",
        params={"repository_id": None},
        timeout=10,
    )
    
    assert response.status_code == 200
    data = response.json()
    entities = data["items"]
    
    if len(entities) == 0:
        pytest.skip("No entities in database")
    
    # Group by label
    by_label = {}
    for entity in entities:
        label = entity.get("label", "Unknown")
        if label not in by_label:
            by_label[label] = []
        by_label[label].append(entity)
    
    print(f"\nDEBUG: Entity counts by label: {dict((k, len(v)) for k, v in by_label.items())}")
    
    # Check each entity type
    for label, entities_of_type in by_label.items():
        if label == "Repository":
            continue  # Repository entities may have different schema
        
        sample = entities_of_type[0]
        expected_entity_type = label.lower()
        
        # BUG: entity_type field missing - WILL FAIL on unfixed code
        assert "entity_type" in sample, (
            f"BUG CONFIRMED: {label} entities missing entity_type field. "
            f"Sample entity keys: {list(sample.keys())}"
        )
        
        # BUG: entity_type should match label.lower()
        assert sample.get("entity_type") == expected_entity_type, (
            f"BUG CONFIRMED: {label} entity has entity_type='{sample.get('entity_type')}' "
            f"but expected '{expected_entity_type}'"
        )
