"""
Repository indexing pipeline.

Orchestrates the full chunk → embed → upsert workflow for indexing
a repository's source code into the Qdrant vector store.

Public API
----------
IndexingPipeline  — runs the indexing workflow
IndexingStats     — statistics returned by the pipeline
"""

from analyzer.pipeline.indexing_pipeline import IndexingPipeline, IndexingStats

__all__ = ["IndexingPipeline", "IndexingStats"]
