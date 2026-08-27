"""
FastAPI dependency functions.

These are injected into route handlers via ``Depends()``.
They reuse the existing analyzer clients — no second implementation.
"""

from __future__ import annotations

from typing import Generator

from fastapi import Depends, HTTPException, status

from analyzer.embeddings.client import EmbeddingClient, EmbeddingConfig, EmbeddingError
from analyzer.graph.neo4j_client import Neo4jClient
from analyzer.retrieval.graph_retriever import GraphRetriever
from analyzer.retrieval.hybrid_retriever import HybridRetriever
from analyzer.vectorstore.qdrant_store import QdrantConfig, QdrantStore
from backend.config import Settings, get_settings


def get_neo4j_client(
    settings: Settings = Depends(get_settings),
) -> Generator[Neo4jClient, None, None]:
    """Yield a connected Neo4jClient, closing it when the request finishes.

    Raises 503 if Neo4j credentials are not configured or the connection
    cannot be established.  Stack traces are never forwarded to the caller.
    """
    if not settings.neo4j_configured:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Neo4j is not configured. Set NEO4J_URI, NEO4J_USERNAME, and NEO4J_PASSWORD.",
        )
    client = Neo4jClient(
        uri=settings.neo4j_uri,
        username=settings.neo4j_username,
        password=settings.neo4j_password,
        database=settings.neo4j_database,
    )
    try:
        client.connect()
        yield client
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Could not connect to Neo4j.",
        ) from exc
    finally:
        client.close()


def get_graph_retriever(
    client: Neo4jClient = Depends(get_neo4j_client),
) -> GraphRetriever:
    """Return a GraphRetriever wrapping the injected Neo4jClient."""
    return GraphRetriever(client)


def get_qdrant_store(
    settings: Settings = Depends(get_settings),
) -> QdrantStore:
    """Return a QdrantStore using the current configuration.

    Raises 503 if Qdrant is not configured.
    The caller is responsible for calling ``ensure_collection()`` before
    the first upsert.
    """
    if not settings.qdrant_configured:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Qdrant is not configured. Set QDRANT_URL.",
        )
    config = QdrantConfig(
        url=settings.qdrant_url,
        api_key=settings.qdrant_api_key or None,
        collection_name=settings.qdrant_collection,
        vector_size=settings.embedding_dimension,
    )
    return QdrantStore(config)


def get_embedding_client(
    settings: Settings = Depends(get_settings),
) -> EmbeddingClient:
    """Return an EmbeddingClient using the current configuration.

    Raises 503 if the embedding API key is not configured.
    """
    if not settings.embedding_configured:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=(
                "Embedding service is not configured. "
                "Set EMBEDDING_API_KEY."
            ),
        )
    config = EmbeddingConfig(
        api_key=settings.embedding_api_key,
        base_url=settings.embedding_base_url,
        model=settings.embedding_model,
        dimension=settings.embedding_dimension,
    )
    return EmbeddingClient(config)


def get_hybrid_retriever(
    graph_retriever: GraphRetriever = Depends(get_graph_retriever),
    qdrant_store: QdrantStore = Depends(get_qdrant_store),
    embedding_client: EmbeddingClient = Depends(get_embedding_client),
) -> HybridRetriever:
    """Return a HybridRetriever combining graph + vector search."""
    return HybridRetriever(
        graph_retriever=graph_retriever,
        qdrant_store=qdrant_store,
        embedding_client=embedding_client,
    )
