"""
Call resolver.

Takes a list of :class:`~analyzer.models.code_intelligence.RepositoryFile`
objects, a :class:`~analyzer.resolution.symbol_index.SymbolIndex`, and
attempts to resolve every :class:`~analyzer.models.code_intelligence.Call`
inside each function/method body to a concrete entity ID.

Resolution is deterministic and follows a strict priority order so the
result is reproducible and easy to reason about.  The resolver never
guesses: when it cannot safely choose a single target it marks the call
``"ambiguous"`` rather than picking arbitrarily.

Priority order
--------------
1. Exact local function/method match in the *same file*
2. Method defined in the *same class* as the caller
3. Inherited / parent-class method (MRO walk using the index)
4. Explicitly imported symbol (``from X import name`` or ``import X as alias``)
5. Any other symbol with the same bare name defined in the *same file*
6. Cross-file symbol (same bare name, unique match across the whole repo)
7. Mark as ``"unresolved"`` (or ``"ambiguous"`` if multiple candidates exist)

Mutation model
--------------
``CallResolver.resolve_all()`` returns a **new** list of
:class:`~analyzer.models.code_intelligence.RepositoryFile` objects with
every ``Call`` inside them replaced by a copy that has ``target_id``,
``target_name``, and ``resolution_status`` filled in.

The original ``RepositoryFile`` objects passed in are **not** mutated.
Callers that do not care about immutability may use
``CallResolver.resolve_in_place()`` instead, which mutates the calls
directly.
"""

from __future__ import annotations

import copy
import logging
import os
from dataclasses import replace
from typing import List, Optional

from analyzer.models.code_intelligence import (
    Call,
    CodeFunction,
    RepositoryFile,
    ResolutionStatus,
)
from analyzer.resolution.symbol_index import SymbolEntry, SymbolIndex

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Public class
# ---------------------------------------------------------------------------


class CallResolver:
    """Resolves :class:`Call` objects against a :class:`SymbolIndex`.

    Parameters
    ----------
    index:
        A pre-built :class:`SymbolIndex`.  Build it with
        ``SymbolIndex.build(repo_files)`` before constructing this class.
    """

    def __init__(self, index: SymbolIndex) -> None:
        self._index = index

    # ------------------------------------------------------------------
    # Main entry points
    # ------------------------------------------------------------------

    def resolve_all(
        self, repo_files: List[RepositoryFile]
    ) -> List[RepositoryFile]:
        """Return new ``RepositoryFile`` objects with all calls resolved.

        The original objects are not mutated.
        """
        result: List[RepositoryFile] = []
        for rf in repo_files:
            result.append(self._resolve_file(rf))
        return result

    def resolve_in_place(self, repo_files: List[RepositoryFile]) -> None:
        """Resolve all calls, mutating the ``Call`` objects in place.

        Useful when immutability is not required and you want to avoid
        the overhead of copying the entire CIM.
        """
        for rf in repo_files:
            self._resolve_file_in_place(rf)

    # ------------------------------------------------------------------
    # File-level dispatch
    # ------------------------------------------------------------------

    def _resolve_file(self, rf: RepositoryFile) -> RepositoryFile:
        """Return a copy of *rf* with all calls resolved."""
        new_rf = copy.copy(rf)

        # Deep-copy classes with resolved methods
        new_classes = []
        for cls in rf.classes:
            new_cls = copy.copy(cls)
            new_methods = []
            for method in cls.methods:
                new_method = copy.copy(method)
                new_method.calls = [
                    self._resolve_call(call, method, rf)
                    for call in method.calls
                ]
                new_methods.append(new_method)
            new_cls.methods = new_methods
            new_classes.append(new_cls)
        new_rf.classes = new_classes

        # Deep-copy module-level functions with resolved calls
        new_functions = []
        for fn in rf.functions:
            new_fn = copy.copy(fn)
            new_fn.calls = [
                self._resolve_call(call, fn, rf)
                for call in fn.calls
            ]
            new_functions.append(new_fn)
        new_rf.functions = new_functions

        return new_rf

    def _resolve_file_in_place(self, rf: RepositoryFile) -> None:
        """Mutate calls in *rf* in place."""
        for cls in rf.classes:
            for method in cls.methods:
                method.calls = [
                    self._resolve_call(call, method, rf)
                    for call in method.calls
                ]
        for fn in rf.functions:
            fn.calls = [
                self._resolve_call(call, fn, rf)
                for call in fn.calls
            ]

    # ------------------------------------------------------------------
    # Single-call resolution
    # ------------------------------------------------------------------

    def _resolve_call(
        self,
        call: Call,
        caller_fn: CodeFunction,
        rf: RepositoryFile,
    ) -> Call:
        """Attempt to resolve *call* and return a new (or the same) Call.

        *caller_fn* is the function/method that contains *call*.
        *rf* is the RepositoryFile that contains *caller_fn*.
        """
        entry = self._find_target(call, caller_fn, rf)

        if entry is None:
            # Check if multiple candidates exist across the whole index
            all_candidates = self._index.lookup(call.callee_name)
            status = (
                ResolutionStatus.AMBIGUOUS
                if len(all_candidates) > 1
                else ResolutionStatus.UNRESOLVED
            )
            return replace(
                call,
                target_id=None,
                target_name=None,
                resolution_status=status,
            )

        return replace(
            call,
            target_id=entry.entity_id,
            target_name=entry.qualified_name,
            resolution_status=ResolutionStatus.RESOLVED,
        )

    # ------------------------------------------------------------------
    # Priority-ordered target search
    # ------------------------------------------------------------------

    def _find_target(
        self,
        call: Call,
        caller_fn: CodeFunction,
        rf: RepositoryFile,
    ) -> Optional[SymbolEntry]:
        """Return the single best :class:`SymbolEntry` for *call*, or
        ``None`` when no unambiguous match is found.

        Priority
        --------
        1. Exact local match in same file (function or method with that name)
        2. Same-class method (when caller is a method)
        3. Inherited / parent-class method (MRO walk)
        4. Explicitly imported symbol
        5. Any symbol in the same file
        6. Cross-file unique symbol
        """
        callee = call.callee_name
        file_path = rf.file_path
        parent_class = caller_fn.parent_class  # None for module-level fns

        # ----------------------------------------------------------
        # Priority 1: exact local match — same file, any entity type
        # ----------------------------------------------------------
        local = self._index.lookup_in_file(callee, file_path)
        if len(local) == 1:
            return local[0]
        if len(local) > 1:
            # Multiple locals with the same bare name (overloads/shadowing)
            return None  # ambiguous

        # ----------------------------------------------------------
        # Priority 2: same-class method
        # ----------------------------------------------------------
        if parent_class:
            same_class = self._index.lookup_method_in_class(callee, parent_class)
            if len(same_class) == 1:
                return same_class[0]
            if len(same_class) > 1:
                return None  # ambiguous

        # ----------------------------------------------------------
        # Priority 3: inherited / parent-class method
        # ----------------------------------------------------------
        if parent_class:
            inherited = self._index.lookup_in_class_hierarchy(
                callee, parent_class
            )
            # Filter out hits already covered by priority 2 (same class)
            inherited = [e for e in inherited if e.parent_class != parent_class]
            if len(inherited) == 1:
                return inherited[0]
            if len(inherited) > 1:
                return None  # ambiguous

        # ----------------------------------------------------------
        # Priority 4: explicitly imported symbol
        # ----------------------------------------------------------
        imported = self._index.resolve_imported_name(callee, file_path)
        if len(imported) == 1:
            return imported[0]
        if len(imported) > 1:
            return None  # ambiguous

        # ----------------------------------------------------------
        # Priority 5: same-file symbol by bare name (redundant with
        #              priority 1 when local is already empty, but kept
        #              for clarity — catches edge-cases where name
        #              appears under a qualified key but not bare key)
        # ----------------------------------------------------------
        # (already handled above — if local was non-empty we would have
        # returned; skip to priority 6)

        # ----------------------------------------------------------
        # Priority 6: cross-file unique match
        # ----------------------------------------------------------
        global_hits = self._index.lookup(callee)
        # Exclude current file's own symbols (already tried above)
        cross_file = [e for e in global_hits if e.file_path != file_path]
        if len(cross_file) == 1:
            return cross_file[0]
        if len(cross_file) > 1:
            return None  # ambiguous

        # ----------------------------------------------------------
        # Priority 7: nothing found → unresolved
        # ----------------------------------------------------------
        return None


# ---------------------------------------------------------------------------
# Convenience factory
# ---------------------------------------------------------------------------


def resolve_repository(
    repo_files: List[RepositoryFile],
) -> List[RepositoryFile]:
    """One-shot helper: build index, resolve, return new RepositoryFiles.

    This is the main public entry point for downstream code that does not
    need to reuse the index or resolver objects.

    Parameters
    ----------
    repo_files:
        All :class:`RepositoryFile` objects in a repository (typically the
        output of ``extract_python`` / ``extract_java`` calls).

    Returns
    -------
    List[RepositoryFile]
        New objects with all :class:`Call` objects annotated with
        ``target_id``, ``target_name``, and ``resolution_status``.
    """
    index = SymbolIndex.build(repo_files)
    resolver = CallResolver(index)
    return resolver.resolve_all(repo_files)
