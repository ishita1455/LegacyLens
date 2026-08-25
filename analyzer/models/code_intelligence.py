"""
Normalized Code Intelligence Model (CIM).

These dataclasses are the language-agnostic intermediate representation
produced by the language-specific extractors.  They are intentionally
free of any database or storage concerns — they will later be mapped to
Neo4j nodes/relationships and fed into the embedding pipeline.

Hierarchy
---------
RepositoryFile
  └─ Import
  └─ CodeClass
        └─ Inheritance
        └─ CodeFunction  (method)
              └─ Parameter
              └─ Call
  └─ CodeFunction  (module-level)
        └─ Parameter
        └─ Call
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import List, Optional


class EntityType(str, Enum):
    FILE = "file"
    CLASS = "class"
    FUNCTION = "function"
    METHOD = "method"
    PARAMETER = "parameter"
    IMPORT = "import"
    CALL = "call"
    INHERITANCE = "inheritance"


@dataclass
class SourceLocation:
    """Zero-based line/column range inside a source file."""

    start_line: int
    end_line: int
    start_col: int = 0
    end_col: int = 0


@dataclass
class Parameter:
    """A single parameter in a function/method signature."""

    name: str
    type_annotation: Optional[str] = None
    default_value: Optional[str] = None


@dataclass
class Call:
    """A function/method call site."""

    callee_name: str
    """Name as it appears at the call site (unresolved at this stage)."""

    caller_name: Optional[str] = None
    """Name of the enclosing function/method, if known."""

    location: Optional[SourceLocation] = None


@dataclass
class Inheritance:
    """An extends / implements relationship."""

    child_class: str
    parent_name: str
    """Unresolved name of the parent class or interface."""


@dataclass
class Import:
    """A single import statement."""

    module: str
    """The imported module or dotted path."""

    alias: Optional[str] = None
    """``import X as Y`` → alias = ``Y``."""

    imported_names: List[str] = field(default_factory=list)
    """``from X import A, B`` → imported_names = [``A``, ``B``]."""

    location: Optional[SourceLocation] = None


@dataclass
class CodeFunction:
    """A function or method definition."""

    id: str
    """Stable identifier: ``<file_path>::<class_name>.<name>`` or ``<file_path>::<name>``."""

    entity_type: EntityType
    """``EntityType.FUNCTION`` or ``EntityType.METHOD``."""

    name: str
    file_path: str
    location: SourceLocation

    parameters: List[Parameter] = field(default_factory=list)
    return_type: Optional[str] = None

    parent_class: Optional[str] = None
    """Set for methods; ``None`` for module-level functions."""

    calls: List[Call] = field(default_factory=list)


@dataclass
class CodeClass:
    """A class definition."""

    id: str
    """Stable identifier: ``<file_path>::<name>``."""

    entity_type: EntityType = EntityType.CLASS

    name: str = ""
    file_path: str = ""
    location: SourceLocation = field(default_factory=lambda: SourceLocation(0, 0))

    parent_classes: List[str] = field(default_factory=list)
    """Unresolved base-class names."""

    methods: List[CodeFunction] = field(default_factory=list)


@dataclass
class RepositoryFile:
    """The top-level CIM node for a single source file."""

    id: str
    """SHA-256 of the file contents (from the ingestion manifest)."""

    entity_type: EntityType = EntityType.FILE

    file_path: str = ""
    """Absolute path to the file."""

    language: str = ""
    """``python``, ``java``, or ``other``."""

    imports: List[Import] = field(default_factory=list)
    classes: List[CodeClass] = field(default_factory=list)
    functions: List[CodeFunction] = field(default_factory=list)
    """Module-level / top-level functions (not inside a class)."""
