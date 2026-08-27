"""Shared/common response schemas."""

from pydantic import BaseModel


class HealthResponse(BaseModel):
    """Response body for GET /health."""

    status: str
    service: str
    version: str

    model_config = {"json_schema_extra": {"example": {"status": "ok", "service": "LegacyLens API", "version": "0.7.0"}}}


class Neo4jHealthResponse(BaseModel):
    """Response body for GET /health/neo4j."""

    status: str
    """``"ok"`` when reachable, ``"unavailable"`` otherwise."""

    detail: str
    """Human-readable message — never exposes credentials."""

    model_config = {
        "json_schema_extra": {
            "example": {"status": "ok", "detail": "Neo4j is reachable."}
        }
    }
