"""
Python AST extractor.

Walks a Tree-sitter parse tree produced by :func:`~analyzer.parsers.python.parser.parse_python`
and returns a populated :class:`~analyzer.models.code_intelligence.RepositoryFile`.

Extracted entities
------------------
- Import / from-import statements
- Class definitions (with base classes)
- Module-level functions
- Methods (functions nested inside a class)
- Parameters (with optional type annotations)
- Function/method calls (unresolved callee names)
"""

from __future__ import annotations

import hashlib
import logging
from typing import List, Optional

from tree_sitter import Node

from analyzer.models.code_intelligence import (
    Call,
    CodeClass,
    CodeFunction,
    EntityType,
    Import,
    Parameter,
    RepositoryFile,
    SourceLocation,
)
from analyzer.parsers.base import ParseResult

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------


def extract_python(parse_result: ParseResult, file_path: str, file_id: str) -> RepositoryFile:
    """Build a :class:`RepositoryFile` CIM from a Python :class:`ParseResult`.

    Parameters
    ----------
    parse_result:
        Result of :func:`~analyzer.parsers.python.parser.parse_python`.
    file_path:
        Absolute path used as the file identifier in CIM nodes.
    file_id:
        SHA-256 of the file (from the ingestion manifest).

    Returns
    -------
    RepositoryFile
        Populated CIM node.  Empty but valid when the source is empty or
        when ``parse_result.root_node`` is ``None``.
    """
    repo_file = RepositoryFile(id=file_id, file_path=file_path, language="python")

    if parse_result.root_node is None:
        return repo_file

    src = parse_result.source
    root = parse_result.root_node

    for node in root.named_children:
        if node.type in ("import_statement", "import_from_statement"):
            imp = _extract_import(node, src)
            if imp:
                repo_file.imports.append(imp)

        elif node.type == "class_definition":
            cls = _extract_class(node, src, file_path)
            repo_file.classes.append(cls)

        elif node.type == "function_definition":
            fn = _extract_function(node, src, file_path, parent_class=None)
            repo_file.functions.append(fn)

    return repo_file


# ---------------------------------------------------------------------------
# Import extraction
# ---------------------------------------------------------------------------


def _extract_import(node: Node, src: bytes) -> Optional[Import]:
    """Extract an Import from an ``import_statement`` or ``import_from_statement``."""
    loc = _loc(node)

    if node.type == "import_statement":
        # import os  /  import os, sys  /  import os as operating_system
        modules: List[str] = []
        alias: Optional[str] = None
        for child in node.named_children:
            if child.type == "dotted_name":
                modules.append(_text(child, src))
            elif child.type == "aliased_import":
                name_node = child.child_by_field_name("name")
                alias_node = child.child_by_field_name("alias")
                if name_node:
                    modules.append(_text(name_node, src))
                if alias_node:
                    alias = _text(alias_node, src)
        if modules:
            return Import(module=modules[0], alias=alias, location=loc)

    elif node.type == "import_from_statement":
        # from pathlib import Path  /  from . import x
        module_node = node.child_by_field_name("module_name")
        module = _text(module_node, src) if module_node else ""
        names: List[str] = []
        for child in node.named_children:
            if child.type == "dotted_name" and child != module_node:
                names.append(_text(child, src))
            elif child.type == "aliased_import":
                name_node = child.child_by_field_name("name")
                if name_node:
                    names.append(_text(name_node, src))
        return Import(module=module, imported_names=names, location=loc)

    return None


# ---------------------------------------------------------------------------
# Class extraction
# ---------------------------------------------------------------------------


def _extract_class(node: Node, src: bytes, file_path: str) -> CodeClass:
    name_node = node.child_by_field_name("name")
    name = _text(name_node, src) if name_node else "<unknown>"
    class_id = _make_id(file_path, name)
    loc = _loc(node)

    parents: List[str] = []
    args_node = node.child_by_field_name("superclasses")
    if args_node:
        for child in args_node.named_children:
            if child.type in ("identifier", "attribute"):
                parents.append(_text(child, src))

    cls = CodeClass(
        id=class_id,
        name=name,
        file_path=file_path,
        location=loc,
        parent_classes=parents,
    )

    body_node = node.child_by_field_name("body")
    if body_node:
        for child in body_node.named_children:
            if child.type == "function_definition":
                method = _extract_function(child, src, file_path, parent_class=name)
                cls.methods.append(method)
            elif child.type == "decorated_definition":
                # Handle @decorator\ndef method(...)
                inner = child.child_by_field_name("definition")
                if inner and inner.type == "function_definition":
                    method = _extract_function(inner, src, file_path, parent_class=name)
                    cls.methods.append(method)

    return cls


# ---------------------------------------------------------------------------
# Function / method extraction
# ---------------------------------------------------------------------------


def _extract_function(
    node: Node,
    src: bytes,
    file_path: str,
    parent_class: Optional[str],
) -> CodeFunction:
    name_node = node.child_by_field_name("name")
    name = _text(name_node, src) if name_node else "<unknown>"

    if parent_class:
        fn_id = _make_id(file_path, f"{parent_class}.{name}")
        entity_type = EntityType.METHOD
    else:
        fn_id = _make_id(file_path, name)
        entity_type = EntityType.FUNCTION

    loc = _loc(node)

    # Return type annotation
    return_type: Optional[str] = None
    ret_node = node.child_by_field_name("return_type")
    if ret_node:
        # child_by_field_name("return_type") gives the type node directly
        return_type = _text(ret_node, src).lstrip("->").strip()

    params = _extract_parameters(node, src)
    calls = _extract_calls(node, src, caller_name=name)

    return CodeFunction(
        id=fn_id,
        entity_type=entity_type,
        name=name,
        file_path=file_path,
        location=loc,
        parameters=params,
        return_type=return_type,
        parent_class=parent_class,
        calls=calls,
    )


# ---------------------------------------------------------------------------
# Parameter extraction
# ---------------------------------------------------------------------------


def _extract_parameters(fn_node: Node, src: bytes) -> List[Parameter]:
    params: List[Parameter] = []
    params_node = fn_node.child_by_field_name("parameters")
    if not params_node:
        return params

    for child in params_node.named_children:
        if child.type == "identifier":
            params.append(Parameter(name=_text(child, src)))
        elif child.type == "typed_parameter":
            # The parameter name has no field label in this grammar version;
            # it is always the first named child.  The type IS labelled "type".
            type_node = child.child_by_field_name("type")
            named = child.named_children
            name_node = named[0] if named else None
            pname = _text(name_node, src) if name_node else ""
            ptype = _text(type_node, src) if type_node else None
            params.append(Parameter(name=pname, type_annotation=ptype))
        elif child.type == "default_parameter":
            name_node = child.child_by_field_name("name")
            val_node = child.child_by_field_name("value")
            pname = _text(name_node, src) if name_node else ""
            pval = _text(val_node, src) if val_node else None
            params.append(Parameter(name=pname, default_value=pval))
        elif child.type == "typed_default_parameter":
            name_node = child.child_by_field_name("name")
            type_node = child.child_by_field_name("type")
            val_node = child.child_by_field_name("value")
            pname = _text(name_node, src) if name_node else ""
            ptype = _text(type_node, src) if type_node else None
            pval = _text(val_node, src) if val_node else None
            params.append(Parameter(name=pname, type_annotation=ptype, default_value=pval))

    return params


# ---------------------------------------------------------------------------
# Call extraction
# ---------------------------------------------------------------------------


def _extract_calls(fn_node: Node, src: bytes, caller_name: str) -> List[Call]:
    """Collect all call expressions inside *fn_node* (recursive)."""
    calls: List[Call] = []

    def _walk(node: Node) -> None:
        if node.type == "call":
            func_node = node.child_by_field_name("function")
            if func_node:
                callee = _callee_name(func_node, src)
                calls.append(
                    Call(
                        callee_name=callee,
                        caller_name=caller_name,
                        location=_loc(node),
                    )
                )
        for child in node.named_children:
            _walk(child)

    body = fn_node.child_by_field_name("body")
    if body:
        _walk(body)
    return calls


def _callee_name(node: Node, src: bytes) -> str:
    """Best-effort callee name from a ``function`` child of a call node."""
    if node.type == "identifier":
        return _text(node, src)
    if node.type == "attribute":
        attr = node.child_by_field_name("attribute")
        return _text(attr, src) if attr else _text(node, src)
    return _text(node, src)


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------


def _text(node: Optional[Node], src: bytes) -> str:
    if node is None:
        return ""
    return src[node.start_byte:node.end_byte].decode("utf-8", errors="replace")


def _loc(node: Node) -> SourceLocation:
    return SourceLocation(
        start_line=node.start_point[0],
        end_line=node.end_point[0],
        start_col=node.start_point[1],
        end_col=node.end_point[1],
    )


def _make_id(file_path: str, qualified_name: str) -> str:
    raw = f"{file_path}::{qualified_name}"
    return hashlib.sha256(raw.encode()).hexdigest()[:16]
