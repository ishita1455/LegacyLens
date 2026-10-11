"""
Streaming indexing service with progress events.
"""
from __future__ import annotations

import logging
from typing import Generator

from analyzer.graph.builder import build_repository_graph
from analyzer.graph.schema import GraphSchema
from analyzer.ingestion.scanner import RepositoryScanError, scan_repository
from analyzer.parsers import parse_java, parse_python
from analyzer.extraction import extract_java, extract_python
from analyzer.pipeline.indexing_pipeline import IndexingPipeline
from analyzer.retrieval.graph_retriever import GraphRetriever
from backend.schemas.progress import (
    LanguageBreakdown, ProgressEvent, SkippedFile, STAGE_PERCENT
)

WARN_THRESHOLD = 0.10

logger = logging.getLogger(__name__)


def run_indexing_with_progress(
    repository_id: str,
    repository_path: str,
    pipeline: IndexingPipeline,
    retriever: GraphRetriever,
) -> Generator[ProgressEvent, None, None]:
    """Run indexing pipeline and yield ProgressEvent at each stage."""

    # Stage 1: Scanning
    logger.info("progress:scanning repository_id=%s", repository_id)
    try:
        manifest = scan_repository(repository_path)
    except RepositoryScanError as exc:
        yield ProgressEvent(
            stage="error",
            percent=0,
            message=str(exc),
            errors=[str(exc)],
        )
        return

    breakdown = _build_breakdown(manifest)

    if breakdown.supported == 0:
        msg = (
            f"No supported files found ({breakdown.total} total files). "
            "LegacyLens supports Python and Java."
        )
        yield ProgressEvent(
            stage="error",
            percent=0,
            message=msg,
            language_breakdown=breakdown,
            errors=[msg],
        )
        return

    is_warning = breakdown.supported_ratio < WARN_THRESHOLD
    warning_message = ""
    if is_warning:
        pct = breakdown.supported_ratio * 100
        warning_message = (
            f"Found {breakdown.supported} supported file(s) out of "
            f"{breakdown.total} total ({pct:.1f}%). "
            f"Only Python and Java files will be indexed."
        )

    yield ProgressEvent(
        stage="scanning",
        percent=STAGE_PERCENT["scanning"],
        message=f"Scanned {breakdown.total} files, found {breakdown.supported} supported",
        language_breakdown=breakdown,
        is_warning=is_warning,
        warning_message=warning_message,
    )

    # Stage 2: Parsing
    logger.info("progress:parsing repository_id=%s", repository_id)
    repo_files = []
    skipped: list[SkippedFile] = []
    files_failed = 0

    for fm in manifest.supported_files:
        if fm.language not in ("python", "java"):
            skipped.append(SkippedFile(path=fm.relative_path, reason="unsupported_language"))
            continue
        try:
            with open(fm.absolute_path, "rb") as f:
                src = f.read()
            
            if fm.language == "python":
                rf = extract_python(parse_python(src), file_path=fm.absolute_path, file_id=fm.sha256)
            else:  # java
                rf = extract_java(parse_java(src), file_path=fm.absolute_path, file_id=fm.sha256)
            
            repo_files.append(rf)
        except Exception as exc:
            logger.warning("parse_error file=%s error=%s", fm.absolute_path, exc)
            files_failed += 1
            skipped.append(SkippedFile(path=fm.relative_path, reason=f"parse_error: {str(exc)[:100]}"))

    yield ProgressEvent(
        stage="parsing",
        percent=STAGE_PERCENT["parsing"],
        message=f"Parsed {len(repo_files)} files ({files_failed} failed)",
        files_parsed=len(repo_files),
        files_failed=files_failed,
        skipped_files=skipped,
    )

    # Stage 3: Embedding
    logger.info("progress:embedding repository_id=%s", repository_id)
    try:
        stats = pipeline.run(repository_id=repository_id, repo_files=repo_files)
    except Exception as exc:
        yield ProgressEvent(
            stage="error",
            percent=STAGE_PERCENT["embedding"],
            message="Embedding failed",
            errors=[str(exc)],
        )
        return

    yield ProgressEvent(
        stage="embedding",
        percent=STAGE_PERCENT["embedding"],
        message=f"Created and indexed {stats.chunks_indexed} chunks",
        chunks_created=stats.chunks_created,
        chunks_indexed=stats.chunks_indexed,
        errors=list(stats.errors),
    )

    # Stage 4: Graph building
    logger.info("progress:graph_building repository_id=%s", repository_id)
    graph_nodes = 0
    graph_edges = 0
    graph_errors: list[str] = list(stats.errors)

    if stats.status != "failed":
        try:
            GraphSchema(retriever._client).apply()
            repo_name = repository_path.rstrip("/\\").split("/")[-1].split("\\")[-1] or repository_id
            graph_result = build_repository_graph(
                repository_files=repo_files,
                repository_name=repo_name,
                client=retriever._client,
                repository_id=repository_id,
            )
            graph_nodes = (
                graph_result.files_processed
                + graph_result.classes
                + graph_result.functions
                + graph_result.methods
            )
            graph_edges = (
                graph_result.calls_resolved
                + graph_result.inheritance_relationships
            )
        except Exception as exc:
            logger.error("graph_build_error repository_id=%s error=%s", repository_id, exc)
            graph_errors.append(f"Graph build failed: {exc}")

    yield ProgressEvent(
        stage="graph_building",
        percent=STAGE_PERCENT["graph_building"],
        message=f"Built knowledge graph ({graph_nodes} nodes, {graph_edges} edges)",
        graph_nodes=graph_nodes,
        graph_edges=graph_edges,
        errors=graph_errors,
    )

    # Stage 5: Complete
    final_status = stats.status
    if graph_errors and final_status == "completed":
        final_status = "partial"

    summary_msg = "Indexing complete" if final_status == "completed" else f"Indexing {final_status}"
    yield ProgressEvent(
        stage="complete",
        percent=100,
        message=summary_msg,
        language_breakdown=breakdown,
        files_parsed=len(repo_files),
        files_failed=files_failed,
        chunks_created=stats.chunks_created,
        chunks_indexed=stats.chunks_indexed,
        graph_nodes=graph_nodes,
        graph_edges=graph_edges,
        skipped_files=skipped,
        errors=graph_errors,
    )


def _build_breakdown(manifest) -> LanguageBreakdown:
    python_count = sum(1 for f in manifest.supported_files if f.language == "python")
    java_count   = sum(1 for f in manifest.supported_files if f.language == "java")
    other_count  = sum(1 for f in manifest.supported_files if f.language not in ("python", "java"))
    return LanguageBreakdown(
        python=python_count,
        java=java_count,
        other=other_count,
        total=manifest.total_files,
    )