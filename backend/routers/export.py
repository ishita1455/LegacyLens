"""
Export endpoints for generating reports and data exports.
"""
from __future__ import annotations

import csv
import io
from typing import List

from fastapi import APIRouter, Depends, HTTPException, Response, status
from fastapi.responses import StreamingResponse

from analyzer.graph.neo4j_client import Neo4jClient
from analyzer.retrieval.graph_retriever import GraphRetriever
from backend.dependencies import get_graph_retriever, get_neo4j_client

router = APIRouter(tags=["Export"])


@router.get(
    "/export/dependencies/csv",
    summary="Export dependencies as CSV",
    description="Generate a CSV file containing all call dependencies in the knowledge graph.",
)
def export_dependencies_csv(
    repository_id: str | None = None,
    retriever: GraphRetriever = Depends(get_graph_retriever),
) -> StreamingResponse:
    """Export all dependencies as CSV file."""
    
    # Query all CALLS relationships from Neo4j
    client = retriever._client
    
    if repository_id:
        query = """
        MATCH (r:Repository {id: $repo_id})-[:CONTAINS]->(f:File)
        MATCH (f)-[:DEFINES]->(caller)
        MATCH (caller)-[rel:CALLS]->(callee)
        RETURN 
            caller.name as caller_name,
            labels(caller)[0] as caller_type,
            caller.file_path as caller_file,
            callee.name as callee_name,
            labels(callee)[0] as callee_type,
            callee.file_path as callee_file
        ORDER BY caller.name, callee.name
        """
        params = {"repo_id": repository_id}
    else:
        query = """
        MATCH (caller)-[rel:CALLS]->(callee)
        RETURN 
            caller.name as caller_name,
            labels(caller)[0] as caller_type,
            caller.file_path as caller_file,
            callee.name as callee_name,
            labels(callee)[0] as callee_type,
            callee.file_path as callee_file
        ORDER BY caller.name, callee.name
        """
        params = {}
    
    try:
        records = client.execute_read(lambda tx: list(tx.run(query, params)))
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to query dependencies",
        ) from exc
    
    # Generate CSV
    output = io.StringIO()
    writer = csv.writer(output)
    
    # Write header
    writer.writerow([
        "Caller Name",
        "Caller Type",
        "Caller File",
        "Callee Name",
        "Callee Type",
        "Callee File",
    ])
    
    # Write data
    for record in records:
        writer.writerow([
            record["caller_name"],
            record["caller_type"],
            record["caller_file"],
            record["callee_name"],
            record["callee_type"],
            record["callee_file"],
        ])
    
    # Return as downloadable file
    output.seek(0)
    filename = f"dependencies_{repository_id or 'all'}.csv"
    
    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get(
    "/export/complexity/csv",
    summary="Export complexity metrics as CSV",
    description="Generate a CSV file with complexity metrics for all code entities.",
)
def export_complexity_csv(
    repository_id: str | None = None,
    client: Neo4jClient = Depends(get_neo4j_client),
) -> StreamingResponse:
    """Export complexity metrics as CSV."""
    
    # Calculate complexity metrics
    if repository_id:
        query = """
        MATCH (r:Repository {id: $repo_id})-[:CONTAINS]->(f:File)
        MATCH (f)-[:DEFINES]->(entity)
        WHERE entity:Function OR entity:Method
        OPTIONAL MATCH (entity)-[:CALLS]->(callee)
        WITH entity, count(callee) as num_calls
        OPTIONAL MATCH (caller)-[:CALLS]->(entity)
        WITH entity, num_calls, count(caller) as num_callers
        RETURN 
            entity.name as name,
            labels(entity)[0] as type,
            entity.file_path as file_path,
            entity.start_line as start_line,
            entity.end_line as end_line,
            (entity.end_line - entity.start_line + 1) as lines_of_code,
            num_calls,
            num_callers,
            (num_calls + num_callers) as complexity_score
        ORDER BY complexity_score DESC
        """
        params = {"repo_id": repository_id}
    else:
        query = """
        MATCH (entity)
        WHERE entity:Function OR entity:Method
        OPTIONAL MATCH (entity)-[:CALLS]->(callee)
        WITH entity, count(callee) as num_calls
        OPTIONAL MATCH (caller)-[:CALLS]->(entity)
        WITH entity, num_calls, count(caller) as num_callers
        RETURN 
            entity.name as name,
            labels(entity)[0] as type,
            entity.file_path as file_path,
            entity.start_line as start_line,
            entity.end_line as end_line,
            (entity.end_line - entity.start_line + 1) as lines_of_code,
            num_calls,
            num_callers,
            (num_calls + num_callers) as complexity_score
        ORDER BY complexity_score DESC
        """
        params = {}
    
    try:
        records = client.execute_read(lambda tx: list(tx.run(query, params)))
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to query complexity metrics",
        ) from exc
    
    # Generate CSV
    output = io.StringIO()
    writer = csv.writer(output)
    
    # Write header
    writer.writerow([
        "Name",
        "Type",
        "File Path",
        "Start Line",
        "End Line",
        "Lines of Code",
        "Calls Out",
        "Calls In",
        "Complexity Score",
    ])
    
    # Write data
    for record in records:
        writer.writerow([
            record["name"],
            record["type"],
            record["file_path"],
            record["start_line"],
            record["end_line"],
            record["lines_of_code"],
            record["num_calls"],
            record["num_callers"],
            record["complexity_score"],
        ])
    
    output.seek(0)
    filename = f"complexity_{repository_id or 'all'}.csv"
    
    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
