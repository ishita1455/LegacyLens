"""
Language-agnostic symbol index.

The ``SymbolIndex`` ingests a collection of :class:`~analyzer.models.code_intelligence.RepositoryFile`
objects and builds several look-up tables so the resolver can find the right
entity for any given call site quickly and without guessing.

Indexed entities
----------------
- Module-level / top-level functions  (Python ``def``, not inside a class)
- Methods                             (Python/Java functions inside a class)
- Classes                             (Python class, Java class)
- Imports                             (which names were imported from where)

Every indexed entry is a :class:`SymbolEntry` that carries the entity's
stable ID, its fully-qualified name, and the file it belongs to.  The same
entry is inserted under *multiple* lookup keys so callers can search by:

- bare name only                   e.g. ``"bark"``
- ``ClassName.method_name``        e.g. ``"Dog.bark"``
- ``module.function_name``         e.g. ``"utils.calculate"``

Design notes
------------
* Lookups return ``List[SymbolEntry]`` — the resolver decides what to do
  with multiple candidates (ambiguous vs. single match).
* The index is intentionally read-only after construction.  Build a new
  one whenever the set of ``RepositoryFile`` objects changes.
* No language-specific logic lives here.  The index treats Python and Java
  the same way; differences are handled by the resolver.
"""

from __future__ import annotations

import os
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Dict, List, Optional

from analyzer.models.code_intelligence import (
    CodeClass,
    CodeFunction,
    EntityType,
    Import,
    RepositoryFile,
)


# ---------------------------------------------------------------------------
# Public data structure
# ---------------------------------------------------------------------------


@dataclass
class SymbolEntry:
    """A single entry in the symbol index.

    Attributes
    ----------
    entity_id:
        Stable SHA-256-derived ID that matches ``CodeFunction.id`` or
        ``CodeClass.id``.
    entity_type:
        ``EntityType.FUNCTION``, ``EntityType.METHOD``, or
        ``EntityType.CLASS``.
    name:
        Bare name of the symbol (e.g. ``"bark"``).
    qualified_name:
        Fully qualified name used inside the file, e.g. ``"Dog.bark"``.
        For module-level functions this equals ``name``.
    file_path:
        Absolute path of the file that defines the symbol.
    parent_class:
        Class name for methods; ``None`` for functions and classes.
    parent_classes:
        Direct base-class/interface names for class entries; empty list
        otherwise.  Used by the resolver for inheritance walk.
    module_name:
        Stem of the file (e.g. ``"utils"`` for ``/repo/utils.py``).
        Allows matching ``utils.calculate`` style calls.
    """

    entity_id: str
    entity_type: EntityType
    name: str
    qualified_name: str
    file_path: str
    parent_class: Optional[str] = None
    parent_classes: List[str] = field(default_factory=list)
    module_name: str = ""


# ---------------------------------------------------------------------------
# Index
# ---------------------------------------------------------------------------


class SymbolIndex:
    """A multi-key lookup table built from a collection of RepositoryFiles.

    Usage::

        index = SymbolIndex.build(repo_files)
        hits = index.lookup("bark")          # all symbols named "bark"
        hits = index.lookup("Dog.bark")      # method-scoped lookup
        hits = index.lookup("utils.calc")    # module-scoped lookup

    The index also stores ``Import`` objects per file so the resolver can
    walk import chains when a name is not found locally.
    """

    def __init__(self) -> None:
        # primary table: lookup_key -> list[SymbolEntry]
        self._table: Dict[str, List[SymbolEntry]] = defaultdict(list)
        # per-file entity lookup: file_path -> list[SymbolEntry]
        self._by_file: Dict[str, List[SymbolEntry]] = defaultdict(list)
        # per-file imports: file_path -> list[Import]
        self._imports: Dict[str, List[Import]] = defaultdict(list)
        # class hierarchy: class_name -> list[parent_names]  (unresolved names)
        self._class_parents: Dict[str, List[str]] = defaultdict(list)
        # all entries (flat)
        self._all_entries: List[SymbolEntry] = []

    # ------------------------------------------------------------------
    # Construction
    # ------------------------------------------------------------------

    @classmethod
    def build(cls, repo_files: List[RepositoryFile]) -> "SymbolIndex":
        """Build and return an index from *repo_files*.

        Parameters
        ----------
        repo_files:
            All ``RepositoryFile`` objects in the repository.  Order does
            not matter.
        """
        idx = cls()
        for rf in repo_files:
            idx._index_file(rf)
        return idx

    def _index_file(self, rf: RepositoryFile) -> None:
        file_path = rf.file_path
        module_name = _module_stem(file_path)

        # Store imports for this file
        for imp in rf.imports:
            self._imports[file_path].append(imp)

        # Index classes
        for cls_node in rf.classes:
            entry = SymbolEntry(
                entity_id=cls_node.id,
                entity_type=EntityType.CLASS,
                name=cls_node.name,
                qualified_name=cls_node.name,
                file_path=file_path,
                parent_class=None,
                parent_classes=list(cls_node.parent_classes),
                module_name=module_name,
            )
            self._add(entry)

            # Track class hierarchy
            if cls_node.parent_classes:
                self._class_parents[cls_node.name].extend(cls_node.parent_classes)

            # Index methods
            for method in cls_node.methods:
                qualified = f"{cls_node.name}.{method.name}"
                m_entry = SymbolEntry(
                    entity_id=method.id,
                    entity_type=EntityType.METHOD,
                    name=method.name,
                    qualified_name=qualified,
                    file_path=file_path,
                    parent_class=cls_node.name,
                    module_name=module_name,
                )
                self._add(m_entry)

        # Index module-level functions
        for fn in rf.functions:
            qualified = fn.name
            f_entry = SymbolEntry(
                entity_id=fn.id,
                entity_type=EntityType.FUNCTION,
                name=fn.name,
                qualified_name=qualified,
                file_path=file_path,
                parent_class=None,
                module_name=module_name,
            )
            self._add(f_entry)

    def _add(self, entry: SymbolEntry) -> None:
        """Register *entry* under all relevant lookup keys.

        Each key is only inserted once per entry to avoid duplicate hits
        when the module stem happens to equal the class name (e.g.
        ``Animal.speak`` indexed in ``Animal.java`` would otherwise appear
        under ``"Animal.speak"`` twice: once as qualified_name and once as
        ``module_name.name``).
        """
        self._all_entries.append(entry)
        self._by_file[entry.file_path].append(entry)

        # Collect all keys, then insert each at most once per entry
        keys: list = []

        # 1. bare name  →  "bark"
        keys.append(entry.name)

        # 2. qualified name  →  "Dog.bark"  (skip if same as bare name)
        if entry.qualified_name != entry.name:
            keys.append(entry.qualified_name)

        # 3. module.name  →  "utils.calculate"  or  "Animal.speak"
        if entry.module_name:
            mod_bare = f"{entry.module_name}.{entry.name}"
            keys.append(mod_bare)
            # 4. module.qualified  →  "utils.Dog.bark"  (skip duplicates)
            if entry.qualified_name != entry.name:
                mod_qual = f"{entry.module_name}.{entry.qualified_name}"
                keys.append(mod_qual)

        # Insert each unique key exactly once
        seen: set = set()
        for key in keys:
            if key not in seen:
                seen.add(key)
                self._table[key].append(entry)

    # ------------------------------------------------------------------
    # Lookup API
    # ------------------------------------------------------------------

    def lookup(self, key: str) -> List[SymbolEntry]:
        """Return all entries whose lookup key matches *key* exactly.

        The key can be any of the forms registered during indexing:
        bare name, ``ClassName.method``, or ``module.name``.
        """
        return list(self._table.get(key, []))

    def lookup_in_file(self, name: str, file_path: str) -> List[SymbolEntry]:
        """Return entries for *name* that are defined in *file_path*."""
        return [e for e in self._by_file.get(file_path, []) if e.name == name]

    def lookup_method_in_class(
        self, method_name: str, class_name: str
    ) -> List[SymbolEntry]:
        """Return method entries matching ``class_name.method_name``."""
        return self.lookup(f"{class_name}.{method_name}")

    def lookup_in_class_hierarchy(
        self, method_name: str, class_name: str
    ) -> List[SymbolEntry]:
        """Walk the inheritance chain of *class_name* looking for *method_name*.

        Returns all matching entries found anywhere in the MRO, deduplicated
        by entity_id.  Only single-level parent resolution is attempted (no
        recursive MRO for deeply nested hierarchies — sufficient for the
        deterministic resolver).
        """
        seen_ids: set = set()
        results: List[SymbolEntry] = []
        visited: set = set()

        def _walk(cname: str) -> None:
            if cname in visited:
                return
            visited.add(cname)
            hits = self.lookup_method_in_class(method_name, cname)
            for h in hits:
                if h.entity_id not in seen_ids:
                    seen_ids.add(h.entity_id)
                    results.append(h)
            for parent in self._class_parents.get(cname, []):
                _walk(parent)

        _walk(class_name)
        return results

    def get_imports(self, file_path: str) -> List[Import]:
        """Return all ``Import`` objects recorded for *file_path*."""
        return list(self._imports.get(file_path, []))

    def get_file_entries(self, file_path: str) -> List[SymbolEntry]:
        """Return all symbol entries defined in *file_path*."""
        return list(self._by_file.get(file_path, []))

    def all_entries(self) -> List[SymbolEntry]:
        """Return every entry in the index (useful for diagnostics)."""
        return list(self._all_entries)

    # ------------------------------------------------------------------
    # Import resolution helpers
    # ------------------------------------------------------------------

    def resolve_imported_name(
        self, name: str, importing_file: str
    ) -> List[SymbolEntry]:
        """Given a bare *name* and the file that calls it, check whether
        that file imports *name* and, if so, return the matching symbols
        from the source module.

        Handles:
        - ``from utils import calculate``  → name = "calculate"
        - ``import utils`` followed by ``utils.calculate`` calls (bare
          name part = "calculate" is looked up by the resolver after
          stripping the module prefix)
        """
        results: List[SymbolEntry] = []
        for imp in self._imports.get(importing_file, []):
            # "from module import name1, name2"
            if name in imp.imported_names:
                # Look for name in the module that was imported
                candidates = self.lookup(name)
                for entry in candidates:
                    stem = _module_stem(entry.file_path)
                    imp_module_stem = imp.module.split(".")[-1]
                    if stem == imp_module_stem or stem == imp.module:
                        results.append(entry)
            # "import module" or "import module as alias" where the caller
            # uses bare name — not directly resolvable here without the
            # object prefix; skip (resolver handles this separately)
        return results

    def find_files_exporting(self, name: str) -> List[SymbolEntry]:
        """Return all entries named *name* across all files."""
        return self.lookup(name)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _module_stem(file_path: str) -> str:
    """Extract the module stem from an absolute file path.

    Examples::

        "/repo/utils.py"          → "utils"
        "/repo/src/helpers.py"    → "helpers"
        "/repo/Calculator.java"   → "Calculator"
        ""                        → ""
    """
    if not file_path:
        return ""
    basename = os.path.basename(file_path)
    stem, _ = os.path.splitext(basename)
    return stem
