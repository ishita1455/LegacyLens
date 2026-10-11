# Requirements: Improved Impact Analysis Entity Selection

## Overview
Replace the single dropdown containing all entity combinations with a two-stage selection interface, and investigate why Impact Analysis shows empty results despite the Neo4j database containing relationship data.

## Requirement 1
**User Story:** As a user, I want to select a source entity first and then choose from relevant target entities, so that I can navigate large codebases more easily.

### Acceptance Criteria
1. WHEN the Impact Analysis page loads THEN the system SHALL display a "Source Entity" dropdown
2. WHEN entities are loading THEN the first dropdown SHALL show a loading indicator
3. WHEN entities are loaded THEN the first dropdown SHALL contain all functions, methods, and classes
4. WHEN no entities exist THEN the first dropdown SHALL display "No entities available - index the repository first"
5. WHEN the user selects a source entity THEN the system SHALL enable the second dropdown

## Requirement 2
**User Story:** As a user, I want the second dropdown to show only entities related to my source selection, so that I can focus on relevant code relationships.

### Acceptance Criteria
1. WHEN a source entity is selected THEN the system SHALL populate the "Target Entity" dropdown with callers and callees
2. WHEN loading target entities THEN the second dropdown SHALL show a loading indicator
3. WHEN the source entity has no relationships THEN the second dropdown SHALL display "No related entities found"
4. WHEN target entities are loaded THEN they SHALL be grouped by relationship type (callers vs callees)
5. WHEN the user selects a target entity THEN the system SHALL perform impact analysis between source and target

## Requirement 3
**User Story:** As a user, I want to see what relationships exist between two entities, so that I understand their dependencies and interactions.

### Acceptance Criteria
1. WHEN both entities are selected THEN the system SHALL display relationship types between them (calls, called_by, shares_file, etc.)
2. WHEN direct relationships exist THEN the system SHALL highlight them in the UI
3. WHEN only indirect relationships exist THEN the system SHALL show the connection path
4. WHEN no relationships exist THEN the system SHALL display "No direct relationship found"
5. WHEN the analysis completes THEN the system SHALL show affected files, callers, callees, and related code

## Requirement 4
**User Story:** As a system administrator, I want to diagnose why Impact Analysis returns empty results, so that users can get meaningful analysis data.

### Acceptance Criteria
1. WHEN entities are queried THEN the backend SHALL verify they exist in Neo4j and have proper metadata
2. WHEN relationships are queried THEN the backend SHALL log the Cypher query and result count
3. WHEN the graph has entities but no CALLS relationships THEN the system SHALL report a graph build issue
4. WHEN CALLS relationships exist but aren't being returned THEN the system SHALL identify the query or filter issue
5. WHEN impact analysis runs THEN the system SHALL return non-empty callers/callees if any CALLS relationships exist for the entity

## Requirement 5
**User Story:** As a developer, I want to verify the Neo4j data integrity and query correctness, so that I can fix the empty results issue.

### Acceptance Criteria
1. WHEN checking graph data THEN the system SHALL provide a debug endpoint that returns raw entity and relationship counts
2. WHEN running impact analysis THEN the system SHALL log the entity ID being queried
3. WHEN querying callers THEN the system SHALL return all incoming CALLS edges for the entity
4. WHEN querying callees THEN the system SHALL return all outgoing CALLS edges for the entity
5. WHEN no results are returned THEN the system SHALL log whether it's due to missing entity, missing relationships, or query issues

## Requirement 6
**User Story:** As a user, I want to search for entities by name within the dropdowns, so that I can quickly find specific functions or classes.

### Acceptance Criteria
1. WHEN a dropdown contains many entities THEN the system SHALL provide a search/filter input
2. WHEN the user types in the filter THEN the dropdown SHALL show only matching entities
3. WHEN filtering THEN the system SHALL match against entity name and file path
4. WHEN no matches are found THEN the system SHALL display "No matches found"
5. WHEN the filter is cleared THEN the system SHALL show all entities again

## Requirement 7
**User Story:** As a user, I want entity labels to be readable and informative, so that I can distinguish between similarly named functions from different files.

### Acceptance Criteria
1. WHEN displaying an entity THEN the label SHALL include both the entity name and filename
2. WHEN displaying an entity THEN the label SHALL show the entity type (function, method, class)
3. WHEN displaying a method THEN the label SHALL include the containing class name
4. WHEN displaying file paths THEN the system SHALL show relative paths from the repository root
5. WHEN labels are too long THEN the system SHALL truncate with ellipsis but show full text on hover
