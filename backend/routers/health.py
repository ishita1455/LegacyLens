"""
Health-check endpoints.

GET /health        — always returns 200 if the API process is running.
GET /health/neo4j  — returns 200 when Neo4j is reachable, 503 otherwise.
                     Never exposes credentials in the response body.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Response, status

from analyzer.graph.neo4j_client import Neo4jClient
from backend.config import Settings, get_settings
from backend.schemas.common import HealthResponse, Neo4jHealthResponse

router = APIRouter(prefix="/health", tags=["Health"])


@router.get(
    "",
    response_model=HealthResponse,
    summary="API liveness check",
    description="Returns `status: ok` whenever the API process is running.",
)
def health_check(settings: Settings = Depends(get_settings)) -> HealthResponse:
    return HealthResponse(
        status="ok",
        service=settings.app_name,
        version=settings.app_version,
    )


@router.get(
    "/neo4j",
    response_model=Neo4jHealthResponse,
    summary="Neo4j connectivity check",
    description=(
        "Attempts a lightweight handshake with the configured Neo4j instance. "
        "Returns `status: ok` when reachable, `status: unavailable` otherwise. "
        "Credentials are never included in the response."
    ),
)
def neo4j_health(
    response: Response,
    settings: Settings = Depends(get_settings),
) -> Neo4jHealthResponse:
    if not settings.neo4j_configured:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return Neo4jHealthResponse(
            status="unavailable",
            detail="Neo4j is not configured.",
        )

    client = Neo4jClient(
        uri=settings.neo4j_uri,
        username=settings.neo4j_username,
        password=settings.neo4j_password,
        database=settings.neo4j_database,
    )
    try:
        client.connect()
        client.verify_connectivity()
        return Neo4jHealthResponse(status="ok", detail="Neo4j is reachable.")
    except Exception:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return Neo4jHealthResponse(
            status="unavailable",
            detail="Neo4j is not reachable. Check connection settings.",
        )
    finally:
        client.close()
