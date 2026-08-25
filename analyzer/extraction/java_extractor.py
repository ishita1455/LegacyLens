"""
Java AST extractor.

Walks a Tree-sitter parse tree produced by :func:`~analyzer.parsers.java.parser.parse_java`
and returns a populated :class:`~analyzer.models.code_intelligence.RepositoryFile`.

Extracted entities
------------------
- import_declaration statements
- class_declaration (with superclass and interfaces)
- method_declaration (with parameters and return type)
- formal_parameter entries
- method_invocation call sites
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


def extract_java(parse_result: ParseResult, file_path: str, file_id: str) -> RepositoryFile:
    """Build a :class:`RepositoryFile` CIM from a Java :class:`ParseResult`.

    Parameters
    ----------
    parse_result:
        Result of :func:`~analyzer.parsers.java.parser.parse_java`.
    file_path:
        Absolute path used as the file identifier in CIM nodes.
    file_id:
        SHA-256 of the file (from the ingestion manifest).

    Returns
    -------
    RepositoryFile
        Populated CIM node.
    """
    repo_file = RepositoryFile(id=file_id, file_path=file_path, language="java")

    if parse_result.root_node is None:
        return repo_file

    src = parse_result.source
    root = parse_result.root_node

    for node in root.named_children:
        if node.type == "import_declaration":
            imp = _extract_import(node, src)
            if imp:
                repo_file.imports.append(imp)
        elif node.type == "class_declaration":
            cls = _extract_class(node, src, file_path)
            repo_file.classes.append(cls)

    return repo_file


# ---------------------------------------------------------------------------
# Import extraction
# ---------------------------------------------------------------------------


def _extract_import(node: Node, src: bytes) -> Optional[Import]:
    loc = _loc(node)
    # Tree-sitter Java: import_declaration → scoped_identifier / identifier
    for child in node.named_children:
        if child.type in ("scoped_identifier", "identifier"):
            full = _text(child, src)
            # Split into module and last identifier
            parts = full.rsplit(".", 1)
            if len(parts) == 2:
                module, name = parts
                return Import(module=module, imported_names=[name], location=loc)
            return Import(module=full, location=loc)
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

    # extends (single class)
    superclass_node = node.child_by_field_name("superclass")
    if superclass_node:
        for child in superclass_node.named_children:
            if child.type in ("type_identifier", "identifier"):
                parents.append(_text(child, src))

    # implements (interfaces)
    interfaces_node = node.child_by_field_name("interfaces")
    if interfaces_node:
        # interfaces_node is a super_interfaces node; its first named child
        # is a type_list node containing the actual type_identifier entries.
        for child in interfaces_node.named_children:
            if child.type == "type_list":
                for type_child in child.named_children:
                    if type_child.type in ("type_identifier", "identifier"):
                        parents.append(_text(type_child, src))
            elif child.type in ("type_identifier", "identifier"):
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
            if child.type == "method_declaration":
                method = _extract_method(child, src, file_path, parent_class=name)
                cls.methods.append(method)
            elif child.type == "constructor_declaration":
                method = _extract_method(child, src, file_path, parent_class=name)
                cls.methods.append(method)

    return cls


# ---------------------------------------------------------------------------
# Method extraction
# ---------------------------------------------------------------------------


def _extract_method(
    node: Node,
    src: bytes,
    file_path: str,
    parent_class: str,
) -> CodeFunction:
    name_node = node.child_by_field_name("name")
    name = _text(name_node, src) if name_node else "<unknown>"
    fn_id = _make_id(file_path, f"{parent_class}.{name}")
    loc = _loc(node)

    # Return type — field name differs between method_declaration and constructor
    return_type: Optional[str] = None
    type_node = node.child_by_field_name("type")
    if type_node:
        return_type = _text(type_node, src)

    params = _extract_parameters(node, src)
    calls = _extract_calls(node, src, caller_name=name)

    return CodeFunction(
        id=fn_id,
        entity_type=EntityType.METHOD,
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


def _extract_parameters(method_node: Node, src: bytes) -> List[Parameter]:
    params: List[Parameter] = []
    formal_params = method_node.child_by_field_name("parameters")
    if not formal_params:
        return params

    for child in formal_params.named_children:
        if child.type == "formal_parameter":
            type_node = child.child_by_field_name("type")
            name_node = child.child_by_field_name("name")
            ptype = _text(type_node, src) if type_node else None
            pname = _text(name_node, src) if name_node else ""
            params.append(Parameter(name=pname, type_annotation=ptype))
        elif child.type == "spread_parameter":
            # varargs: Type... name
            inner = child.named_children
            pname = _text(inner[-1], src) if inner else ""
            ptype = _text(inner[0], src) if len(inner) > 1 else None
            params.append(Parameter(name=pname, type_annotation=ptype))

    return params


# ---------------------------------------------------------------------------
# Call extraction
# ---------------------------------------------------------------------------


def _extract_calls(method_node: Node, src: bytes, caller_name: str) -> List[Call]:
    calls: List[Call] = []

    def _walk(node: Node) -> None:
        if node.type == "method_invocation":
            name_node = node.child_by_field_name("name")
            callee = _text(name_node, src) if name_node else _text(node, src)
            calls.append(
                Call(
                    callee_name=callee,
                    caller_name=caller_name,
                    location=_loc(node),
                )
            )
        for child in node.named_children:
            _walk(child)

    body = method_node.child_by_field_name("body")
    if body:
        _walk(body)
    return calls


# ---------------------------------------------------------------------------
# Helpers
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
