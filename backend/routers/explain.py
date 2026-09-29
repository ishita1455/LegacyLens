"""
Explanation endpoint — Step 10.

POST /explain/{entity_id}
    Request body:  ExplainRequest  (query, depth, limit, repository_id — all optional)
    Response:      ExplanationResponse

Returns a source-grounded LLM explanation for the specified code entity.

Error mapping:
    EntityNotFoundError  -> 404
    LLMConfigError       -> 503
    LLMError             -> 503
    Exception            -> 500 (detail never exposes internals)
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status

from analyzer.llm.client import LLMConfigError, LLMError
from analyzer.rag.explanation_service import EntityNotFoundError, ExplanationService
from backend.dependencies import get_explanation_service
from backend.schemas.explanation import ExplainRequest, ExplanationResponse

router = APIRouter(tags=["Explanation"])


@router.post(
    "/explain/{entity_id}",
    response_model=ExplanationResponse,
    summary="Explain a code entity",
    description=(
        "Retrieve graph context and semantic code chunks for the entity, "
        "assemble grounded evidence, call the LLM through OpenRouter, and "
        "return a source-grounded explanation.\n\n"
        "Requires ``OPENROUTER_API_KEY``, ``NEO4J_PASSWORD``, "
        "``EMBEDDING_API_KEY``, and ``QDRANT_URL`` to be configured.\n\n"
        "Returns ``503`` when any required external service is unavailable."
    ),
    responses={
        200: {"description": "Successful explanation"},
        404: {"description": "Entity not found"},
        422: {"description": "Validation error (invalid depth or limit)"},
        503: {"description": "Required external service unavailable"},
        500: {"description": "Unexpected internal error"},
    },
)
def explain_entity(
    entity_id: str,
    body: ExplainRequest = ExplainRequest(),
    service: ExplanationService = Depends(get_explanation_service),
) -> ExplanationResponse:
    """Generate a source-grounded explanation for a code entity."""
    try:
        result = service.explain(
            entity_id=entity_id,
            query=body.query or "",
            repository_id=body.repository_id,
            depth=body.depth,
            limit=body.limit,
        )
    except EntityNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except LLMConfigError:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=(
                "LLM service is not configured. "
                "Set OPENROUTER_API_KEY and OPENROUTER_MODEL."
            ),
        )
    except LLMError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="LLM service error. Please try again later.",
        ) from exc
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="An unexpected error occurred.",
        )

    return ExplanationResponse.from_explanation_result(result)


@router.post(
    "/explain/{entity_id}/business-rules",
    response_model=ExplanationResponse,
    summary="Extract business rules from code entity",
    description=(
        "Analyze a code entity and extract all business rules, validation logic, "
        "decision criteria, and domain constraints. Focuses on WHAT the code enforces."
    ),
)
def extract_business_rules(
    entity_id: str,
    body: ExplainRequest = ExplainRequest(),
    service: ExplanationService = Depends(get_explanation_service),
) -> ExplanationResponse:
    """Extract business rules and domain logic from a code entity."""
    try:
        result = service.extract_business_rules(
            entity_id=entity_id,
            repository_id=body.repository_id,
            depth=body.depth,
            limit=body.limit,
        )
    except EntityNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except LLMConfigError:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="LLM service is not configured.",
        )
    except LLMError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="LLM service error.",
        ) from exc
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="An unexpected error occurred.",
        )

    return ExplanationResponse.from_explanation_result(result)


@router.post(
    "/explain/{entity_id}/change-impact",
    response_model=ExplanationResponse,
    summary="Analyze change impact for code entity",
    description=(
        "Analyze what would be affected if this entity were modified. "
        "Returns direct and indirect dependents, potential breaking changes, "
        "and areas requiring testing."
    ),
)
def analyze_change_impact(
    entity_id: str,
    body: ExplainRequest = ExplainRequest(),
    service: ExplanationService = Depends(get_explanation_service),
) -> ExplanationResponse:
    """Analyze the impact of changing a code entity."""
    try:
        result = service.analyze_change_impact(
            entity_id=entity_id,
            repository_id=body.repository_id,
            depth=body.depth,
            limit=body.limit,
        )
    except EntityNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except LLMConfigError:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="LLM service is not configured.",
        )
    except LLMError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="LLM service error.",
        ) from exc
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="An unexpected error occurred.",
        )

    return ExplanationResponse.from_explanation_result(result)
