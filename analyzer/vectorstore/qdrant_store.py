"""
Qdrant vector-store wrapper.

All Qdrant-specific logic is contained here.  The rest of the application
uses :class:`QdrantStore` and :class:`VectorSearchResult` only, so the
underlying database can be swapped or mocked at the boundary.

Environment variables
---------------------
QDRANT_URL          Full URL of the Qdrant instance, e.g.
                    ``http://localhost:6333``.  Defaults to that value.
QDRANT_API_KEY      API key for Qdrant Cloud.  Leave empty for local.
QDRANT_COLLECTION   Collection name.  Defaults to ``legacylens_code``.
EMBEDDING_DIMENSION Dimension of the vectors being stored.
                    Defaults to ``1536`` (text-embedding-3-small).
"""

from __future__ import annotations

import logging
import os
import uuid
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)

_DEFAULT_URL = "http://localhost:6333"
_DEFAULT_COLLECTION = "legacylens_code"
_DEFAULT_DIMENSION = 1536


# ---------------------------------------------------------------------------
# Public exception
# ---------------------------------------------------------------------------


class QdrantError(RuntimeError):
    """Raised on Qdrant connection or operation failures."""


# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------


@dataclass
class QdrantConfig:
    """Qdrant connection configuration.

    Build with :meth:`from_env` for production use.
    """

    url: str = _DEFAULT_URL
    api_key: Optional[str] = None
    collection_name: str = _DEFAULT_COLLECTION
    vector_size: int = _DEFAULT_DIMENSION

    @classmethod
    def from_env(cls) -> "QdrantConfig":
        """Construct config from environment variables."""
        return cls(
            url=os.environ.get("QDRANT_URL", _DEFAULT_URL),
            api_key=os.environ.get("QDRANT_API_KEY") or None,
            collection_name=os.environ.get("QDRANT_COLLECTION", _DEFAULT_COLLECTION),
            vector_size=int(
                os.environ.get("EMBEDDING_DIMENSION", str(_DEFAULT_DIMENSION))
            ),
        )


# ---------------------------------------------------------------------------
# Result dataclass
# ---------------------------------------------------------------------------


@dataclass
class VectorSearchResult:
    """One result from a Qdrant nearest-neighbour search.

    Attributes
    ----------
    chunk_id:
        Deterministic chunk ID (matches ``CodeChunk.chunk_id``).
    entity_id:
        Stable Neo4j node ID of the matched entity.
    score:
        Cosine similarity score in [0, 1].  Higher is more similar.
    payload:
        Full Qdrant point payload (entity_name, file_path, etc.).
    """

    chunk_id: str
    entity_id: str
    score: float
    payload: Dict[str, Any] = field(default_factory=dict)

    @property
    def entity_name(self) -> Optional[str]:
        return self.payload.get("entity_name")

    @property
    def file_path(self) -> Optional[str]:
        return self.payload.get("file_path")

    @property
    def entity_type(self) -> Optional[str]:
        return self.payload.get("entity_type")

    @property
    def language(self) -> Optional[str]:
        return self.payload.get("language")


# ---------------------------------------------------------------------------
# QdrantStore
# ---------------------------------------------------------------------------


class QdrantStore:
    """Thin wrapper around the Qdrant Python client.

    The underlying ``qdrant_client`` SDK is imported lazily so the class
    can be imported even when the package is not installed — unit tests
    can mock the store entirely without needing a real Qdrant instance.

    Parameters
    ----------
    config:
        :class:`QdrantConfig` instance.
    """

    def __init__(self, config: QdrantConfig) -> None:
        self._config = config
        self._client = None  # lazy-initialized

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    def ensure_collection(self) -> None:
        """Create the collection if it does not already exist.

        Uses cosine distance because embedding models are typically
        normalised.  Safe to call multiple times (idempotent).
        """
        try:
            from qdrant_client import QdrantClient
            from qdrant_client.models import Distance, VectorParams
        except ImportError as exc:
            raise QdrantError(
                "The 'qdrant-client' package is required. "
                "Install it with: pip install qdrant-client"
            ) from exc

        client = self._get_client()
        existing = [c.name for c in client.get_collections().collections]
        if self._config.collection_name not in existing:
            client.create_collection(
                collection_name=self._config.collection_name,
                vectors_config=VectorParams(
                    size=self._config.vector_size,
                    distance=Distance.COSINE,
                ),
            )
            logger.info(
                "Created Qdrant collection '%s' (dim=%d)",
                self._config.collection_name,
                self._config.vector_size,
            )
        else:
            logger.debug(
                "Qdrant collection '%s' already exists.",
                self._config.collection_name,
            )

    def health_check(self) -> bool:
        """Return ``True`` when Qdrant is reachable, ``False`` otherwise."""
        try:
            client = self._get_client()
            client.get_collections()
            return True
        except Exception as exc:
            logger.warning("Qdrant health check failed: %s", exc)
            return False

    # ------------------------------------------------------------------
    # Write operations
    # ------------------------------------------------------------------

    def upsert(
        self,
        chunk_id: str,
        vector: List[float],
        payload: Dict[str, Any],
    ) -> None:
        """Insert or update a single point.

        Parameters
        ----------
        chunk_id:
            Deterministic string ID.  Converted to a UUID-based Qdrant
            point ID internally so the Qdrant client is satisfied.
        vector:
            Dense float embedding vector.
        payload:
            Metadata stored alongside the vector.
        """
        from qdrant_client.models import PointStruct

        point = PointStruct(
            id=_str_to_uuid(chunk_id),
            vector=vector,
            payload={**payload, "chunk_id": chunk_id},
        )
        self._get_client().upsert(
            collection_name=self._config.collection_name,
            points=[point],
        )

    def upsert_batch(
        self,
        chunk_ids: List[str],
        vectors: List[List[float]],
        payloads: List[Dict[str, Any]],
    ) -> None:
        """Upsert multiple points in one call.

        All three lists must have the same length.
        """
        if not chunk_ids:
            return
        if not (len(chunk_ids) == len(vectors) == len(payloads)):
            raise ValueError(
                "chunk_ids, vectors, and payloads must all have the same length."
            )

        from qdrant_client.models import PointStruct

        points = [
            PointStruct(
                id=_str_to_uuid(cid),
                vector=vec,
                payload={**pay, "chunk_id": cid},
            )
            for cid, vec, pay in zip(chunk_ids, vectors, payloads)
        ]
        self._get_client().upsert(
            collection_name=self._config.collection_name,
            points=points,
        )
        logger.debug(
            "Upserted %d points to collection '%s'.",
            len(points),
            self._config.collection_name,
        )

    def delete_by_repository(self, repository_id: str) -> None:
        """Delete all points whose payload ``repository_id`` matches.

        Useful when re-indexing a repository from scratch.
        """
        from qdrant_client.models import FieldCondition, Filter, MatchValue

        self._get_client().delete(
            collection_name=self._config.collection_name,
            points_selector=Filter(
                must=[
                    FieldCondition(
                        key="repository_id",
                        match=MatchValue(value=repository_id),
                    )
                ]
            ),
        )
        logger.info(
            "Deleted all points for repository '%s' from '%s'.",
            repository_id,
            self._config.collection_name,
        )

    # ------------------------------------------------------------------
    # Read operations
    # ------------------------------------------------------------------

    def search(
        self,
        query_vector: List[float],
        limit: int = 10,
        repository_id: Optional[str] = None,
    ) -> List[VectorSearchResult]:
        """Return the *limit* most similar points to *query_vector*.

        Parameters
        ----------
        query_vector:
            Embedded representation of the search query.
        limit:
            Maximum number of results.  Capped at 50 internally.
        repository_id:
            When set, restrict results to a single repository.

        Returns
        -------
        List[VectorSearchResult]
            Ordered by descending similarity score.
        """
        limit = min(limit, 50)

        query_filter = None
        if repository_id:
            from qdrant_client.models import FieldCondition, Filter, MatchValue

            query_filter = Filter(
                must=[
                    FieldCondition(
                        key="repository_id",
                        match=MatchValue(value=repository_id),
                    )
                ]
            )

        hits = self._get_client().search(
            collection_name=self._config.collection_name,
            query_vector=query_vector,
            limit=limit,
            query_filter=query_filter,
            with_payload=True,
        )

        results: List[VectorSearchResult] = []
        for hit in hits:
            payload = hit.payload or {}
            results.append(
                VectorSearchResult(
                    chunk_id=payload.get("chunk_id", str(hit.id)),
                    entity_id=payload.get("entity_id", ""),
                    score=hit.score,
                    payload=payload,
                )
            )
        return results

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _get_client(self):
        """Return the cached Qdrant client, creating it if needed."""
        if self._client is None:
            try:
                from qdrant_client import QdrantClient
            except ImportError as exc:
                raise QdrantError(
                    "The 'qdrant-client' package is required. "
                    "Install it with: pip install qdrant-client"
                ) from exc

            kwargs: Dict[str, Any] = {"url": self._config.url}
            if self._config.api_key:
                kwargs["api_key"] = self._config.api_key

            self._client = QdrantClient(**kwargs)
            logger.debug("Qdrant client connected to %s.", self._config.url)
        return self._client


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _str_to_uuid(s: str) -> str:
    """Derive a deterministic UUID-v5 string from *s*.

    Qdrant accepts UUID strings as point IDs.  Using UUID-v5 over the
    ``chunk_id`` guarantees uniqueness and determinism.
    """
    return str(uuid.uuid5(uuid.NAMESPACE_DNS, s))
