# Design: Indexing Progress Bar with Smart Error Handling

## Architecture Overview

This feature replaces the fire-and-forget POST that returns only after the entire
indexing pipeline finishes with a streaming approach: the backend emits
**Server-Sent Events (SSE)** as each stage of the pipeline completes, and the
frontend consumes those events to drive a real-time progress bar.

The existing `POST /repositories/{id}/index` endpoint is **unchanged** — it
remains the synchronous trigger that can be used by scripts or CI pipelines.
A new `GET /repositories/{id}/index/progress` SSE endpoint is added alongside
it and called by the React UI.

### Stage → Percentage Mapping

| Stage           | % on enter | % on complete |
|-----------------|-----------|--------------|
| scanning        | 0 %       | 20 %         |
| parsing         | 20 %       | 45 %         |
| embedding       | 45 %       | 75 %         |
| graph_building  | 75 %       | 95 %         |
| complete        | 100 %     | 100 %        |

### Warning Threshold

A **warning** is shown when supported files (Python + Java) are > 0 but
represent **< 10 %** of total discovered files. The user is given a
"Proceed / Cancel" choice before the pipeline continues. If supported count is
exactly 0, indexing is aborted with an error immediately.

### Component Diagram

```
┌─────────────────────────────────────────────────────────────┐
│  Frontend (React)                                            │
│                                                              │
│  RepositoryManager.jsx                                       │
│    └── IndexingProgressPanel.jsx  (NEW)                      │
│          ├── ProgressBar                                     │
│          ├── StageLabel                                      │
│          ├── LanguageWarningBanner  (conditional)            │
│          └── CompletionSummary     (conditional)             │
│                                                              │
│  services/api.js  — openIndexingStream(repositoryId, path)  │
└────────────────────────┬────────────────────────────────────┘
                         │  GET /repositories/{id}/index/progress
                         │  (SSE — text/event-stream)
┌────────────────────────▼────────────────────────────────────┐
│  Backend (FastAPI)                                           │
│                                                              │
│  routers/repositories.py                                     │
│    GET  /{id}/index/progress  (NEW SSE endpoint)             │
│    POST /{id}/index           (UNCHANGED)                    │
│                                                              │
│  services/indexing_progress_service.py  (NEW)                │
│    run_indexing_with_progress(repository_id, path)           │
│      → yields ProgressEvent dataclasses                      │
│      → orchestrates scan → parse → embed → graph            │
│                                                              │
│  schemas/progress.py  (NEW)                                  │
└─────────────────────────────────────────────────────────────┘
```

---

## Data Models

### Backend — `backend/schemas/progress.py` (new file)

```python
from __future__ import annotations
from dataclasses import dataclass, field
from typing import Dict, List, Literal, Optional


# ── stage literal ───────────────────────────────────────────
Stage = Literal[
    "scanning", "parsing", "embedding", "graph_building", "complete", "error"
]

STAGE_PERCENT: Dict[Stage, int] = {
    "scanning":      20,
    "parsing":       45,
    "embedding":     75,
    "graph_building": 95,
    "complete":      100,
    "error":         0,
}


@dataclass
class LanguageBreakdown:
    """Per-language file counts from the scan stage."""
    python: int = 0
    java: int = 0
    other: int = 0
    total: int = 0

    @property
    def supported(self) -> int:
        return self.python + self.java

    @property
    def supported_ratio(self) -> float:
        return self.supported / self.total if self.total > 0 else 0.0


@dataclass
class SkippedFile:
    path: str
    reason: str   # "unsupported_language" | "parse_error" | "binary"


@dataclass
class ProgressEvent:
    """A single SSE event payload."""
    stage: Stage
    percent: int
    message: str

    # Optional enrichment per stage
    language_breakdown: Optional[LanguageBreakdown] = None
    files_parsed: int = 0
    files_failed: int = 0
    chunks_created: int = 0
    chunks_indexed: int = 0
    graph_nodes: int = 0
    graph_edges: int = 0
    skipped_files: List[SkippedFile] = field(default_factory=list)
    errors: List[str] = field(default_factory=list)

    # "warning" flag used to surface the low-support-ratio situation
    is_warning: bool = False
    warning_message: str = ""
```

### Frontend TypeScript shapes (in JSDoc comments)

```javascript
/**
 * @typedef {Object} LanguageBreakdown
 * @property {number} python
 * @property {number} java
 * @property {number} other
 * @property {number} total
 * @property {number} supported   // python + java
 */

/**
 * @typedef {Object} ProgressEvent
 * @property {'scanning'|'parsing'|'embedding'|'graph_building'|'complete'|'error'} stage
 * @property {number}  percent       // 0-100
 * @property {string}  message
 * @property {boolean} is_warning
 * @property {string}  warning_message
 * @property {LanguageBreakdown|null} language_breakdown
 * @property {number}  files_parsed
 * @property {number}  files_failed
 * @property {number}  chunks_created
 * @property {number}  chunks_indexed
 * @property {number}  graph_nodes
 * @property {number}  graph_edges
 * @property {Array<{path:string,reason:string}>} skipped_files
 * @property {string[]} errors
 */
```

---

## API Design

### New endpoint — SSE progress stream

```
GET /repositories/{repository_id}/index/progress?repository_path={path}
```

- **Query param**: `repository_path` — same value the user would put in the POST body.
- **Response**: `Content-Type: text/event-stream`
- Each SSE message is a JSON-serialised `ProgressEvent`, e.g.:

```
data: {"stage":"scanning","percent":20,"message":"Scanning files...","language_breakdown":{"python":12,"java":3,"other":185,"total":200,"supported":15},"is_warning":true,"warning_message":"Found 15 supported files out of 200 total (7.5%). Only Python and Java files will be indexed."}

data: {"stage":"parsing","percent":45,"message":"Parsing and extracting... (15 files)","files_parsed":14,"files_failed":1,...}

data: {"stage":"embedding","percent":75,"message":"Chunking and embedding... (87 chunks)","chunks_created":87,...}

data: {"stage":"graph_building","percent":95,"message":"Building knowledge graph...","graph_nodes":42,"graph_edges":31}

data: {"stage":"complete","percent":100,"message":"Indexing complete.","chunks_indexed":87,"graph_nodes":42,...}
```

- On a hard error (e.g. path not found) the stream emits one `{"stage":"error",...}` event
  and closes.
- The `POST /{id}/index` endpoint signature is **not changed**.

---

## Implementation Details

### Backend — `backend/services/indexing_progress_service.py` (new file)

```python
"""
Streaming indexing service.

Runs the same pipeline as the synchronous index_repository endpoint,
but yields ProgressEvent objects after each stage so the SSE endpoint
can push real-time updates to the browser.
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

WARN_THRESHOLD = 0.10   # <10% supported files triggers a warning

logger = logging.getLogger(__name__)


def run_indexing_with_progress(
    repository_id: str,
    repository_path: str,
    pipeline: IndexingPipeline,
    retriever: GraphRetriever,
) -> Generator[ProgressEvent, None, None]:
    """
    Run the full indexing pipeline and yield ProgressEvent at each stage.

    Yields
    ------
    ProgressEvent
        One event per stage transition: scanning → parsing → embedding →
        graph_building → complete (or error).
    """

    # ── Stage 1: Scanning ────────────────────────────────────────────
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

    # Build language breakdown from manifest
    breakdown = _build_breakdown(manifest)

    # Guard: no supported files → hard error
    if breakdown.supported == 0:
        msg = (
            f"No Python or Java files found in the repository "
            f"({breakdown.total} total files). "
            "LegacyLens currently supports Python and Java only."
        )
        yield ProgressEvent(
            stage="error",
            percent=0,
            message=msg,
            language_breakdown=breakdown,
            errors=[msg],
        )
        return

    # Determine warning flag
    is_warning = breakdown.supported_ratio < WARN_THRESHOLD
    warning_message = ""
    if is_warning:
        pct = breakdown.supported_ratio * 100
        warning_message = (
            f"Found {breakdown.supported} supported file(s) out of "
            f"{breakdown.total} total ({pct:.1f}%). "
            "Only Python and Java files will be indexed."
        )

    yield ProgressEvent(
        stage="scanning",
        percent=STAGE_PERCENT["scanning"],
        message="Scanning files...",
        language_breakdown=breakdown,
        is_warning=is_warning,
        warning_message=warning_message,
    )
    logger.info(
        "progress:scanning_complete repository_id=%s supported=%d total=%d warning=%s",
        repository_id, breakdown.supported, breakdown.total, is_warning,
    )

    # ── Stage 2: Parsing ─────────────────────────────────────────────
    logger.info("progress:parsing repository_id=%s", repository_id)
    repo_files = []
    skipped: list[SkippedFile] = []
    files_failed = 0

    for fm in manifest.supported_files:
        if fm.language not in ("python", "java"):
            skipped.append(SkippedFile(path=fm.relative_path, reason="unsupported_language"))
            continue
        try:
            src = open(fm.absolute_path, "rb").read()
            if fm.language == "python":
                rf = extract_python(parse_python(src), file_path=fm.absolute_path, file_id=fm.sha256)
            else:
                rf = extract_java(parse_java(src), file_path=fm.absolute_path, file_id=fm.sha256)
            repo_files.append(rf)
        except Exception as exc:
            logger.warning("parse_error file=%s error=%s", fm.absolute_path, exc)
            files_failed += 1
            skipped.append(SkippedFile(path=fm.relative_path, reason=f"parse_error: {exc}"))

    yield ProgressEvent(
        stage="parsing",
        percent=STAGE_PERCENT["parsing"],
        message=f"Parsing and extracting... ({len(repo_files)} files)",
        files_parsed=len(repo_files),
        files_failed=files_failed,
        skipped_files=skipped,
    )
    logger.info(
        "progress:parsing_complete repository_id=%s parsed=%d failed=%d",
        repository_id, len(repo_files), files_failed,
    )

    # ── Stage 3: Embedding ───────────────────────────────────────────
    logger.info("progress:embedding repository_id=%s", repository_id)
    try:
        stats = pipeline.run(repository_id=repository_id, repo_files=repo_files)
    except Exception as exc:
        yield ProgressEvent(
            stage="error",
            percent=STAGE_PERCENT["embedding"],
            message="Embedding failed.",
            errors=[str(exc)],
        )
        return

    yield ProgressEvent(
        stage="embedding",
        percent=STAGE_PERCENT["embedding"],
        message=f"Chunking and embedding... ({stats.chunks_created} chunks)",
        chunks_created=stats.chunks_created,
        chunks_indexed=stats.chunks_indexed,
        errors=list(stats.errors),
    )
    logger.info(
        "progress:embedding_complete repository_id=%s chunks_created=%d chunks_indexed=%d",
        repository_id, stats.chunks_created, stats.chunks_indexed,
    )

    # ── Stage 4: Graph building ──────────────────────────────────────
    logger.info("progress:graph_building repository_id=%s", repository_id)
    graph_nodes = 0
    graph_edges = 0
    graph_errors: list[str] = list(stats.errors)

    if stats.status != "failed":
        try:
            GraphSchema(retriever._client).apply()
            repo_name = repository_path.rstrip("/").split("/")[-1] or repository_id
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
        message="Building knowledge graph...",
        graph_nodes=graph_nodes,
        graph_edges=graph_edges,
        errors=graph_errors,
    )

    # ── Stage 5: Complete ────────────────────────────────────────────
    final_status = stats.status
    if graph_errors and final_status == "completed":
        final_status = "partial"

    summary_msg = "Indexing complete." if final_status == "completed" else f"Indexing {final_status}."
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
    logger.info(
        "progress:complete repository_id=%s status=%s chunks_indexed=%d graph_nodes=%d",
        repository_id, final_status, stats.chunks_indexed, graph_nodes,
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
```

### Backend — router addition in `backend/routers/repositories.py`

```python
import asyncio
import json
from fastapi import Query
from fastapi.responses import StreamingResponse
from backend.services.indexing_progress_service import run_indexing_with_progress
from backend.utils.path_utils import translate_to_container_path, is_outside_container_mount


@router.get(
    "/{repository_id}/index/progress",
    summary="Stream indexing progress (SSE)",
    description=(
        "Opens a Server-Sent Events stream that emits one JSON event per "
        "indexing stage: scanning → parsing → embedding → graph_building → complete. "
        "The existing POST /{id}/index endpoint is unaffected."
    ),
    response_class=StreamingResponse,
)
def stream_index_progress(
    repository_id: str,
    repository_path: str = Query(..., description="Absolute path to repository"),
    retriever: GraphRetriever = Depends(get_graph_retriever),
    pipeline: IndexingPipeline = Depends(get_indexing_pipeline),
):
    container_path = translate_to_container_path(repository_path)

    if is_outside_container_mount(repository_path):
        async def _error():
            yield _sse_line({"stage": "error", "percent": 0,
                             "message": "Path is outside the Docker volume mount."})
        return StreamingResponse(_error(), media_type="text/event-stream")

    # Ensure repository node exists
    repo = retriever.get_repository(repository_id)
    if repo is None:
        client = retriever._client
        client.execute_query(
            "MERGE (r:Repository {id: $id}) SET r.name = $name",
            {"id": repository_id, "name": repository_id},
        )

    # Store final stats so GET /index/status still works
    def _gen():
        for event in run_indexing_with_progress(
            repository_id=repository_id,
            repository_path=container_path,
            pipeline=pipeline,
            retriever=retriever,
        ):
            if event.stage == "complete":
                # Persist to status store using existing IndexingStats shape
                from analyzer.pipeline.indexing_pipeline import IndexingStats
                final_stats = IndexingStats(
                    repository_id=repository_id,
                    files_discovered=event.language_breakdown.total if event.language_breakdown else 0,
                    files_processed=event.files_parsed,
                    files_failed=event.files_failed,
                    chunks_created=event.chunks_created,
                    chunks_indexed=event.chunks_indexed,
                    graph_nodes_created=event.graph_nodes,
                    graph_relationships_created=event.graph_edges,
                    errors=event.errors,
                )
                from datetime import datetime, timezone
                _STATUS_STORE[repository_id] = (
                    final_stats,
                    datetime.now(timezone.utc).isoformat(),
                )
            yield _sse_line(event.__dict__ if hasattr(event, '__dict__') else vars(event))

    return StreamingResponse(
        _gen(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",  # disable nginx buffering
        },
    )


def _sse_line(data: dict) -> str:
    """Serialise a dict to an SSE data line."""
    import dataclasses, json
    # Handle dataclasses nested inside the event
    def _default(obj):
        if dataclasses.is_dataclass(obj):
            return dataclasses.asdict(obj)
        raise TypeError(f"Not serializable: {type(obj)}")
    return f"data: {json.dumps(data, default=_default)}\n\n"
```

### Frontend — `frontend/src/services/api.js` addition

```javascript
/**
 * Open an SSE stream for live indexing progress.
 *
 * @param {string} repositoryId
 * @param {string} repositoryPath
 * @param {function(ProgressEvent): void} onEvent  - called for each stage update
 * @param {function(string): void}        onError  - called on stream error
 * @returns {EventSource} - caller can call .close() to abort
 */
export const openIndexingStream = (repositoryId, repositoryPath, onEvent, onError) => {
  const url = `${API_BASE_URL}/repositories/${repositoryId}/index/progress`
    + `?repository_path=${encodeURIComponent(repositoryPath)}`;

  const es = new EventSource(url);

  es.onmessage = (e) => {
    try {
      const event = JSON.parse(e.data);
      onEvent(event);
      if (event.stage === 'complete' || event.stage === 'error') {
        es.close();
      }
    } catch (parseErr) {
      onError('Failed to parse progress event');
      es.close();
    }
  };

  es.onerror = () => {
    onError('Connection to server was lost. Check indexing status manually.');
    es.close();
  };

  return es;
};
```

### Frontend — `frontend/src/components/IndexingProgressPanel.jsx` (new file)

```jsx
import { useState, useEffect, useRef } from 'react';
import { FiCheckCircle, FiAlertTriangle, FiX, FiAlertCircle } from 'react-icons/fi';
import './IndexingProgressPanel.css';

/**
 * Displays live SSE progress for an indexing run.
 *
 * Props:
 *   events      – array of ProgressEvent objects received so far
 *   onProceed   – callback called when user clicks "Proceed" after a warning
 *   onCancel    – callback called when user clicks "Cancel"
 *   isPaused    – true while waiting for user to acknowledge a warning
 */
const STAGE_LABELS = {
  scanning:      'Scanning files',
  parsing:       'Parsing and extracting',
  embedding:     'Chunking and embedding',
  graph_building:'Building knowledge graph',
  complete:      'Complete',
  error:         'Error',
};

const IndexingProgressPanel = ({ events, onProceed, onCancel, isPaused }) => {
  const latest = events[events.length - 1];
  if (!latest) return null;

  const isComplete = latest.stage === 'complete';
  const isError    = latest.stage === 'error';
  const showWarning = latest.is_warning && isPaused;

  return (
    <div className="progress-panel">
      {/* Progress bar */}
      {!isError && (
        <div className="progress-track">
          <div
            className={`progress-fill ${isComplete ? 'complete' : ''}`}
            style={{ width: `${latest.percent}%` }}
          />
        </div>
      )}

      {/* Stage label */}
      <p className="stage-label">
        {latest.percent}% — {latest.message}
      </p>

      {/* Warning banner with proceed / cancel */}
      {showWarning && (
        <div className="warning-banner">
          <FiAlertTriangle className="warning-icon" />
          <div className="warning-body">
            <strong>Limited language support detected</strong>
            <p>{latest.warning_message}</p>
            {latest.language_breakdown && (
              <ul className="lang-breakdown">
                <li>Python: {latest.language_breakdown.python}</li>
                <li>Java: {latest.language_breakdown.java}</li>
                <li>Other (will be skipped): {latest.language_breakdown.other}</li>
                <li>Total files: {latest.language_breakdown.total}</li>
              </ul>
            )}
            <div className="warning-actions">
              <button className="btn btn-success btn-sm" onClick={onProceed}>
                Proceed with supported files
              </button>
              <button className="btn btn-secondary btn-sm" onClick={onCancel}>
                Cancel
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Error state */}
      {isError && (
        <div className="alert alert-error">
          <FiX size={20} />
          <div>
            <strong>Indexing failed</strong>
            <p>{latest.message}</p>
            {latest.language_breakdown && latest.language_breakdown.supported === 0 && (
              <p>No Python or Java files were found. Only these languages are supported.</p>
            )}
          </div>
        </div>
      )}

      {/* Completion summary */}
      {isComplete && (
        <div className="completion-summary alert alert-success">
          <FiCheckCircle size={20} />
          <div className="result-details">
            <h3>Indexing Complete</h3>
            <div className="stats-grid-small">
              <StatItem label="Total files scanned" value={latest.language_breakdown?.total ?? 0} />
              <StatItem label="Python files"  value={latest.language_breakdown?.python ?? 0} />
              <StatItem label="Java files"    value={latest.language_breakdown?.java ?? 0} />
              <StatItem label="Files parsed"  value={latest.files_parsed} />
              <StatItem label="Files failed"  value={latest.files_failed} />
              <StatItem label="Chunks indexed" value={latest.chunks_indexed} />
              <StatItem label="Graph nodes"   value={latest.graph_nodes} />
              <StatItem label="Graph edges"   value={latest.graph_edges} />
            </div>

            {latest.skipped_files?.length > 0 && (
              <SkippedFilesSection files={latest.skipped_files} />
            )}
            {latest.errors?.length > 0 && (
              <ErrorsSection errors={latest.errors} />
            )}
          </div>
        </div>
      )}
    </div>
  );
};

const StatItem = ({ label, value }) => (
  <div className="stat-item">
    <span className="stat-label">{label}</span>
    <span className="stat-value">{value}</span>
  </div>
);

const SkippedFilesSection = ({ files }) => (
  <div className="errors-section">
    <h4>Skipped files ({files.length})</h4>
    <ul>
      {files.map((f, i) => (
        <li key={i}><code>{f.path}</code> — {f.reason}</li>
      ))}
    </ul>
  </div>
);

const ErrorsSection = ({ errors }) => (
  <div className="errors-section">
    <h4>Errors</h4>
    <ul>
      {errors.map((e, i) => <li key={i}>{e}</li>)}
    </ul>
  </div>
);

export default IndexingProgressPanel;
```

### Frontend — `RepositoryManager.jsx` changes

```jsx
// Import additions
import { openIndexingStream } from '../services/api';
import IndexingProgressPanel from '../components/IndexingProgressPanel';

// New state
const [progressEvents, setProgressEvents] = useState([]);
const [isPaused, setIsPaused]             = useState(false);
const [streamRef, setStreamRef]           = useState(null);

// Replace handleIndex
const handleIndex = () => {
  if (!repositoryPath || !repositoryId) {
    setError('Please provide both repository path and ID');
    return;
  }
  setIsIndexing(true);
  setError(null);
  setIndexingResult(null);
  setProgressEvents([]);
  setIsPaused(false);

  const es = openIndexingStream(
    repositoryId,
    repositoryPath,
    (event) => {
      setProgressEvents(prev => [...prev, event]);
      if (event.stage === 'complete') setIsIndexing(false);
      if (event.stage === 'error')    setIsIndexing(false);
      // Pause on warning: wait for user acknowledgement
      if (event.is_warning && event.stage === 'scanning') setIsPaused(true);
    },
    (errMsg) => {
      setError(errMsg);
      setIsIndexing(false);
    }
  );
  setStreamRef(es);
};

const handleProceed = () => setIsPaused(false);  // stream continues uninterrupted
const handleCancel  = () => {
  streamRef?.close();
  setIsIndexing(false);
  setProgressEvents([]);
};

// In JSX, replace the spinner + result block with:
// {progressEvents.length > 0 && (
//   <IndexingProgressPanel
//     events={progressEvents}
//     onProceed={handleProceed}
//     onCancel={handleCancel}
//     isPaused={isPaused}
//   />
// )}
```

> **Note on the warning "pause":** The SSE stream itself does not pause — the
> backend continues emitting events. The `isPaused` flag controls only whether
> the UI surfaces the warning banner with action buttons. If the user clicks
> "Cancel" the EventSource is closed and the result is discarded; if they click
> "Proceed" `isPaused` is cleared and the summary renders normally when
> `complete` arrives. This keeps the backend stateless.

---

## Error Handling

| Situation | Backend behaviour | Frontend display |
|---|---|---|
| Path does not exist | Emit `stage="error"` with scan error message | Red error panel |
| No Python/Java files | Emit `stage="error"` with language breakdown | Red error panel with language counts |
| < 10% supported files | Emit `stage="scanning"` with `is_warning=true` | Yellow warning banner; Proceed/Cancel |
| Parse failures on some files | Emit them in `skipped_files` on parsing event | Shown in completion summary |
| Embedding batch failure | `IndexingPipeline` records in errors; partial status | Errors section in summary |
| Graph build failure | Error appended; status → partial | Errors section in summary |
| SSE connection dropped | `EventSource.onerror` fires | Error message + "Check Status" button |

---

## Correctness Properties

*A property is a characteristic or behavior that should hold true across all valid executions of a system — essentially, a formal statement about what the system should do. Properties serve as the bridge between human-readable specifications and machine-verifiable correctness guarantees.*

### Property 1: Progress percentage is monotonically non-decreasing

*For any* sequence of `ProgressEvent` objects yielded by
`run_indexing_with_progress`, the `percent` field of each successive event
SHALL be greater than or equal to the `percent` of the preceding event.

**Validates: Requirements 1.1, 1.2**

---

### Property 2: Zero supported files always produces an error event

*For any* `RepositoryManifest` in which the total count of Python and Java
files is zero, `run_indexing_with_progress` SHALL yield exactly one event
whose `stage` is `"error"` and SHALL yield no further events after it.

**Validates: Requirements 2.1**

---

### Property 3: Low-support-ratio manifests produce a warning event

*For any* `RepositoryManifest` in which the supported file count `S` satisfies
`0 < S / total < 0.10`, the first event yielded by
`run_indexing_with_progress` with `stage = "scanning"` SHALL have
`is_warning = True` and `warning_message` SHALL contain both `S` and `total`.

**Validates: Requirements 2.2, 2.3**

---

### Property 4: Language breakdown in scan event matches manifest

*For any* `RepositoryManifest`, the `language_breakdown` field of the emitted
`scanning` event SHALL satisfy:

- `language_breakdown.python` equals the count of files with `language == "python"` in the manifest
- `language_breakdown.java` equals the count of files with `language == "java"` in the manifest
- `language_breakdown.total` equals `manifest.total_files`

**Validates: Requirements 2.3, 4.3**

---

### Property 5: Pipeline receives only supported files after a warning

*For any* manifest that triggers a warning (0 < supported_ratio < 0.10),
the `repo_files` list passed to `pipeline.run(...)` SHALL contain only
`RepositoryFile` objects derived from files whose `language` is `"python"` or
`"java"` in the manifest.

**Validates: Requirements 2.5**

---

### Property 6: Every stage event carries stage name and percent

*For any* `ProgressEvent` emitted by `run_indexing_with_progress`, the event
SHALL have a non-empty `stage` field drawn from
`{"scanning","parsing","embedding","graph_building","complete","error"}` and a
`percent` value in the range `[0, 100]`.

**Validates: Requirements 4.2**

---

### Property 7: Parsing event counts match actual parse outcomes

*For any* set of `FileMetadata` objects processed during the parsing stage,
the emitted `parsing` event SHALL satisfy:

- `files_parsed + files_failed == count of Python/Java files in the manifest`
- `skipped_files` contains exactly one entry per failed or unsupported file

**Validates: Requirements 4.4, 3.3, 3.4**

---

### Property 8: Completion summary displays per-language counts

*For any* `complete` event rendered by `IndexingProgressPanel`, the rendered
output SHALL contain the `python`, `java`, and `other` counts from the event's
`language_breakdown` field.

**Validates: Requirements 3.1, 3.2**

---

### Property 9: Status store round-trip after streaming completion

*For any* indexing run that emits a `complete` event via the SSE endpoint,
a subsequent `GET /repositories/{id}/index/status` SHALL return an
`IndexStatistics` object whose `chunks_indexed`, `files_processed`,
`graph_nodes_created`, and `errors` fields equal those from the `complete`
event.

**Validates: Requirements 5.5**

---

### Property 10: Terminal events are always last

*For any* call to `run_indexing_with_progress`, the generator SHALL be
exhausted (raise `StopIteration`) immediately after yielding the first event
whose `stage` is `"complete"` or `"error"`.

**Validates: Requirements 4.5**
