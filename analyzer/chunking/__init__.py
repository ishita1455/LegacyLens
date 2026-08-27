"""
Source-code chunking layer.

Converts CIM (Code Intelligence Model) objects into ``CodeChunk`` records
suitable for embedding and storage in Qdrant.

Public API
----------
CodeChunk     — dataclass representing one embeddable unit of source code
CodeChunker   — converts RepositoryFile objects into CodeChunk lists
chunk_repository_files — one-shot convenience function
"""

from analyzer.chunking.chunker import CodeChunk, CodeChunker, chunk_repository_files

__all__ = ["CodeChunk", "CodeChunker", "chunk_repository_files"]
