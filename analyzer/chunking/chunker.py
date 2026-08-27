"""
Semantic source-code chunker.

Produces :class:`CodeChunk` records from the existing CIM
(:class:`~analyzer.models.code_intelligence.RepositoryFile`) objects.

Design principles
-----------------
* Chunk boundaries follow AST/CIM entity boundaries (class, function, method)
  rather than arbitrary character/line counts — this preserves semantic
  coherence in embeddings.
* Every chunk carries the stable entity ``id`` from the CIM so it can be
  linked back to the Neo4j graph node at retrieval time.
* Chunk IDs are deterministic: ``sha256("<entity_id>:chunk")[:16]`` so
  re-indexing the same repository always produces the same IDs.

Chunk types produced
--------------------
- ``function``  — module-level function body
- ``method``    — method body inside a class
- ``class``     — class header + (optionally) its methods concatenated
- ``file``      — catch-all for files with no extractable entities
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from analyzer.models.code_intelligence import (
    CodeClass,
    CodeFunction,
    EntityType,
    RepositoryFile,
)


# ---------------------------------------------------------------------------
# CodeChunk dataclass
# ---------------------------------------------------------------------------


@dataclass
class CodeChunk:
    """One embeddable unit of source code.

    Attributes
    ----------
    chunk_id:
        Deterministic ID derived from the entity ID.
    entity_id:
        Stable SHA-256-derived ID that matches the Neo4j node ID.
    repository_id:
        ID of the repository that owns this chunk.
    file_id:
        ``RepositoryFile.id`` (SHA-256 of file contents).
    file_path:
        Absolute path to the source file.
    language:
        ``"python"`` or ``"java"``.
    entity_type:
        One of ``"function"``, ``"method"``, ``"class"``, ``"file"``.
    entity_name:
        Human-readable name, e.g. ``"calculate"`` or ``"Dog.bark"``.
    content:
        The source-code text (or a descriptive summary) to be embedded.
    start_line:
        Zero-based start line in the source file.
    end_line:
        Zero-based end line in the source file.
    metadata:
        Additional key-value pairs (parent_class, return_type, etc.)
        passed through to Qdrant as payload.
    """

    chunk_id: str
    entity_id: str
    repository_id: str
    file_id: str
    file_path: str
    language: str
    entity_type: str
    entity_name: str
    content: str
    start_line: int = 0
    end_line: int = 0
    metadata: Dict[str, Any] = field(default_factory=dict)

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def to_payload(self) -> Dict[str, Any]:
        """Return a flat dict suitable for storing in Qdrant point payload."""
        return {
            "chunk_id": self.chunk_id,
            "entity_id": self.entity_id,
            "repository_id": self.repository_id,
            "file_id": self.file_id,
            "file_path": self.file_path,
            "language": self.language,
            "entity_type": self.entity_type,
            "entity_name": self.entity_name,
            "start_line": self.start_line,
            "end_line": self.end_line,
            **self.metadata,
        }


# ---------------------------------------------------------------------------
# CodeChunker
# ---------------------------------------------------------------------------


class CodeChunker:
    """Convert :class:`~analyzer.models.code_intelligence.RepositoryFile`
    objects into :class:`CodeChunk` lists.

    Parameters
    ----------
    repository_id:
        Stable repository identifier (used in every chunk's metadata).
    include_file_chunks:
        When ``True``, emit a ``"file"``-type chunk for files that have
        no extractable CIM entities.  Defaults to ``True``.
    """

    def __init__(
        self,
        repository_id: str,
        include_file_chunks: bool = True,
    ) -> None:
        self._repository_id = repository_id
        self._include_file_chunks = include_file_chunks

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def chunk_file(self, rf: RepositoryFile) -> List[CodeChunk]:
        """Return all chunks for a single :class:`RepositoryFile`."""
        chunks: List[CodeChunk] = []

        for cls in rf.classes:
            chunks.extend(self._chunk_class(rf, cls))

        for fn in rf.functions:
            chunks.append(self._chunk_function(rf, fn))

        # Fallback: if the file has no recognised entities emit a file chunk
        if not chunks and self._include_file_chunks:
            chunks.append(self._chunk_file_fallback(rf))

        return chunks

    def chunk_files(self, repo_files: List[RepositoryFile]) -> List[CodeChunk]:
        """Chunk every file in *repo_files* and return a flat list."""
        all_chunks: List[CodeChunk] = []
        for rf in repo_files:
            all_chunks.extend(self.chunk_file(rf))
        return all_chunks

    # ------------------------------------------------------------------
    # Internal chunking helpers
    # ------------------------------------------------------------------

    def _chunk_function(
        self,
        rf: RepositoryFile,
        fn: CodeFunction,
        parent_class: Optional[str] = None,
    ) -> CodeChunk:
        entity_type = "method" if fn.entity_type == EntityType.METHOD else "function"
        qualified_name = (
            f"{fn.parent_class}.{fn.name}" if fn.parent_class else fn.name
        )

        content = _describe_function(fn)

        metadata: Dict[str, Any] = {}
        if fn.return_type:
            metadata["return_type"] = fn.return_type
        if fn.parent_class:
            metadata["parent_class"] = fn.parent_class
        if fn.parameters:
            metadata["param_count"] = len(fn.parameters)

        return CodeChunk(
            chunk_id=_chunk_id(fn.id),
            entity_id=fn.id,
            repository_id=self._repository_id,
            file_id=rf.id,
            file_path=rf.file_path,
            language=rf.language,
            entity_type=entity_type,
            entity_name=qualified_name,
            content=content,
            start_line=fn.location.start_line,
            end_line=fn.location.end_line,
            metadata=metadata,
        )

    def _chunk_class(
        self,
        rf: RepositoryFile,
        cls: CodeClass,
    ) -> List[CodeChunk]:
        chunks: List[CodeChunk] = []

        # One chunk for the class itself (header + parent list)
        class_content = _describe_class(cls)
        class_meta: Dict[str, Any] = {}
        if cls.parent_classes:
            class_meta["parent_classes"] = ", ".join(cls.parent_classes)
        if cls.methods:
            class_meta["method_count"] = len(cls.methods)

        chunks.append(
            CodeChunk(
                chunk_id=_chunk_id(cls.id),
                entity_id=cls.id,
                repository_id=self._repository_id,
                file_id=rf.id,
                file_path=rf.file_path,
                language=rf.language,
                entity_type="class",
                entity_name=cls.name,
                content=class_content,
                start_line=cls.location.start_line,
                end_line=cls.location.end_line,
                metadata=class_meta,
            )
        )

        # One chunk per method
        for method in cls.methods:
            chunks.append(self._chunk_function(rf, method, parent_class=cls.name))

        return chunks

    def _chunk_file_fallback(self, rf: RepositoryFile) -> CodeChunk:
        """Emit a minimal file-level chunk for files with no CIM entities."""
        # Use the RepositoryFile.id itself as the entity_id for file chunks
        return CodeChunk(
            chunk_id=_chunk_id(rf.id),
            entity_id=rf.id,
            repository_id=self._repository_id,
            file_id=rf.id,
            file_path=rf.file_path,
            language=rf.language,
            entity_type="file",
            entity_name=rf.file_path.split("/")[-1].split("\\")[-1],
            content=f"Source file: {rf.file_path} (language: {rf.language})",
            start_line=0,
            end_line=0,
            metadata={},
        )


# ---------------------------------------------------------------------------
# Convenience factory
# ---------------------------------------------------------------------------


def chunk_repository_files(
    repository_files: List[RepositoryFile],
    repository_id: str,
    include_file_chunks: bool = True,
) -> List[CodeChunk]:
    """One-shot helper: chunk all files in a repository.

    Parameters
    ----------
    repository_files:
        Output of the extraction pipeline.
    repository_id:
        Stable repository identifier.
    include_file_chunks:
        Emit a file-level fallback chunk for files with no CIM entities.

    Returns
    -------
    List[CodeChunk]
        Flat list of all chunks across all files.
    """
    chunker = CodeChunker(
        repository_id=repository_id,
        include_file_chunks=include_file_chunks,
    )
    return chunker.chunk_files(repository_files)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _chunk_id(entity_id: str) -> str:
    """Return a deterministic chunk ID derived from the entity ID."""
    raw = f"{entity_id}:chunk"
    return hashlib.sha256(raw.encode()).hexdigest()[:16]


def _describe_function(fn: CodeFunction) -> str:
    """Build a human-readable text description of a function/method."""
    parts: List[str] = []

    entity_word = "method" if fn.entity_type == EntityType.METHOD else "function"
    qualified = f"{fn.parent_class}.{fn.name}" if fn.parent_class else fn.name
    parts.append(f"{entity_word.capitalize()}: {qualified}")

    if fn.parameters:
        params = ", ".join(
            p.name + (f": {p.type_annotation}" if p.type_annotation else "")
            for p in fn.parameters
        )
        parts.append(f"Parameters: {params}")

    if fn.return_type:
        parts.append(f"Returns: {fn.return_type}")

    # Resolved calls are useful context for semantic search
    resolved_calls = [
        c.target_name or c.callee_name
        for c in fn.calls
        if c.target_name or c.callee_name
    ]
    if resolved_calls:
        parts.append(f"Calls: {', '.join(resolved_calls[:10])}")

    return "\n".join(parts)


def _describe_class(cls: CodeClass) -> str:
    """Build a human-readable text description of a class."""
    parts: List[str] = [f"Class: {cls.name}"]

    if cls.parent_classes:
        parts.append(f"Inherits: {', '.join(cls.parent_classes)}")

    if cls.methods:
        method_names = [m.name for m in cls.methods]
        parts.append(f"Methods: {', '.join(method_names[:20])}")

    return "\n".join(parts)
