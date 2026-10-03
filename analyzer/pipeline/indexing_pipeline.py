"""
Repository indexing pipeline.

Orchestrates: RepositoryFile list → CodeChunker → EmbeddingClient (batched)
              → QdrantStore.upsert_batch → IndexingStats

Design:
- Accepts pre-extracted RepositoryFile objects
- Idempotent: calls delete_by_repository before upserting
- Only Qdrant data modified — Neo4j graph never touched
- Batch size from EmbeddingClient._config.batch_size (default 100)
- Per-batch failure caught, recorded in errors, pipeline continues
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import List, Optional

from analyzer.chunking.chunker import CodeChunker
from analyzer.embeddings.client import EmbeddingClient, EmbeddingError
from analyzer.models.code_intelligence import RepositoryFile
from analyzer.vectorstore.qdrant_store import QdrantError, QdrantStore

logger = logging.getLogger(__name__)


@dataclass
class IndexingStats:
    repository_id: str
    files_discovered: int = 0
    files_processed: int = 0
    files_failed: int = 0
    chunks_created: int = 0
    chunks_indexed: int = 0
    embedding_batches: int = 0
    graph_nodes_created: int = 0
    graph_relationships_created: int = 0
    status: str = "completed"  # "completed" | "partial" | "failed"
    errors: List[str] = field(default_factory=list)


class IndexingPipeline:
    """Orchestrates the full chunk → embed → upsert workflow.

    Parameters
    ----------
    qdrant_store:
        Configured :class:`~analyzer.vectorstore.qdrant_store.QdrantStore`.
    embedding_client:
        Configured :class:`~analyzer.embeddings.client.EmbeddingClient`.
    chunker:
        Optional pre-built :class:`~analyzer.chunking.chunker.CodeChunker`.
        When *None*, a new instance is created per ``run()`` call using the
        supplied ``repository_id``.
    """

    def __init__(
        self,
        qdrant_store: QdrantStore,
        embedding_client: EmbeddingClient,
        chunker: Optional[CodeChunker] = None,
    ) -> None:
        self._qdrant = qdrant_store
        self._embedder = embedding_client
        self._chunker = chunker

    def run(
        self,
        repository_id: str,
        repo_files: List[RepositoryFile],
    ) -> IndexingStats:
        """Run the indexing pipeline for a repository.

        Parameters
        ----------
        repository_id:
            Stable SHA-256-derived ID matching the Neo4j graph node.
        repo_files:
            Pre-extracted CIM objects for this repository.

        Returns
        -------
        IndexingStats
            Detailed statistics about the indexing run.
        """
        stats = IndexingStats(
            repository_id=repository_id,
            files_processed=len(repo_files),
        )

        # Step 1: ensure the Qdrant collection exists
        try:
            self._qdrant.ensure_collection()
            logger.info("qdrant_collection: collection ensured for repository %s", repository_id)
        except Exception as exc:
            stats.status = "failed"
            stats.errors.append(f"Failed to ensure Qdrant collection: {exc}")
            return stats

        # Step 2: delete stale vectors (idempotency — delete before upsert)
        try:
            self._qdrant.delete_by_repository(repository_id)
            logger.info("qdrant_delete: deleted existing vectors for repository %s", repository_id)
        except Exception as exc:
            stats.status = "failed"
            stats.errors.append(f"Failed to delete existing vectors: {exc}")
            return stats

        # Step 3: chunk all files
        chunker = self._chunker or CodeChunker(repository_id=repository_id)
        chunks = chunker.chunk_files(repo_files)
        stats.chunks_created = len(chunks)
        logger.info("chunking: produced %d chunks from %d files", len(chunks), len(repo_files))

        if not chunks:
            # No chunks to index — still a successful run
            return stats

        # Step 4: embed + upsert in batches
        batch_size = max(
            1,
            getattr(getattr(self._embedder, "_config", None), "batch_size", 100),
        )

        for batch_start in range(0, len(chunks), batch_size):
            batch = chunks[batch_start : batch_start + batch_size]
            contents = [c.content for c in batch]

            # --- embed ---
            try:
                vectors = self._embedder.embed_batch(contents)
                stats.embedding_batches += 1
                logger.info(
                    "embedding: completed batch %d with %d items",
                    stats.embedding_batches,
                    len(batch),
                )
            except EmbeddingError as exc:
                stats.errors.append(
                    f"Embedding batch {stats.embedding_batches + 1} failed: {exc}"
                )
                continue
            except Exception as exc:
                stats.errors.append(
                    f"Unexpected error embedding batch: {exc}"
                )
                continue

            # --- upsert ---
            chunk_ids = [c.chunk_id for c in batch]
            payloads = [c.to_payload() for c in batch]

            try:
                self._qdrant.upsert_batch(chunk_ids, vectors, payloads)
                stats.chunks_indexed += len(batch)
                logger.info(
                    "qdrant_upsert: upserted batch; running total chunks_indexed=%d",
                    stats.chunks_indexed,
                )
            except Exception as exc:
                stats.errors.append(
                    f"Qdrant upsert batch {stats.embedding_batches} failed: {exc}"
                )

        # Step 5: determine final status
        if stats.errors:
            stats.status = (
                "failed" if stats.chunks_indexed == 0 else "partial"
            )
        else:
            stats.status = "completed"

        return stats
