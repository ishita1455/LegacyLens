"""
JavaScript/TypeScript code intelligence extractor.
"""
from __future__ import annotations

from typing import List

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


def extract_javascript(
    parse_result: ParseResult,
    file_path: str,
    file_id: str,
) -> RepositoryFile:
    """Extract code intelligence from JavaScript/TypeScript AST.

    Parameters
    ----------
    parse_result:
        Tree-sitter parse result.
    file_path:
        Relative file path.
    file_id:
        Stable file identifier (SHA-256).

    Returns
    -------
    RepositoryFile
        Code intelligence model for this file.
    """
    root = parse_result.tree.root_node
    source = parse_result.source
    
    classes: List[CodeClass] = []
    functions: List[CodeFunction] = []
    imports: List[Import] = []
    
    # Extract classes
    for node in _find_nodes(root, ["class_declaration"]):
        class_def = _extract_class(node, source, file_path, file_id)
        if class_def:
            classes.append(class_def)
    
    # Extract functions
    for node in _find_nodes(root, ["function_declaration", "arrow_function", "function_expression"]):
        func_def = _extract_function(node, source, file_path, file_id, None)
        if func_def:
            functions.append(func_def)
    
    # Extract imports
    for node in _find_nodes(root, ["import_statement"]):
        import_stmt = _extract_import(node, source)
        if import_stmt:
            imports.append(import_stmt)
    
    return RepositoryFile(
        id=file_id,
        file_path=file_path,
        language=parse_result.language,
        classes=classes,
        functions=functions,
        imports=imports,
    )


def _find_nodes(root, types: List[str]):
    """Recursively find nodes of given types."""
    results = []
    
    def traverse(node):
        if node.type in types:
            results.append(node)
        for child in node.children:
            traverse(child)
    
    traverse(root)
    return results


def _extract_class(node, source: bytes, file_path: str, file_id: str) -> CodeClass | None:
    """Extract class definition."""
    name_node = node.child_by_field_name("name")
    if not name_node:
        return None
    
    name = source[name_node.start_byte:name_node.end_byte].decode("utf-8")
    
    # Extract base classes
    bases = []
    heritage = node.child_by_field_name("heritage")
    if heritage:
        for child in heritage.children:
            if child.type == "identifier":
                bases.append(source[child.start_byte:child.end_byte].decode("utf-8"))
    
    # Extract methods
    methods = []
    body = node.child_by_field_name("body")
    if body:
        for method_node in body.children:
            if method_node.type == "method_definition":
                method = _extract_method(method_node, source, file_path, file_id, name)
                if method:
                    methods.append(method)
    
    location = SourceLocation(
        start_line=node.start_point[0],
        end_line=node.end_point[0],
        start_col=node.start_point[1],
        end_col=node.end_point[1],
    )
    
    return CodeClass(
        id=f"{file_path}::{name}",
        name=name,
        file_path=file_path,
        location=location,
        parent_classes=bases,
        methods=methods,
    )


def _extract_method(node, source: bytes, file_path: str, file_id: str, class_name: str) -> CodeFunction | None:
    """Extract method from class."""
    name_node = node.child_by_field_name("name")
    if not name_node:
        return None
    
    name = source[name_node.start_byte:name_node.end_byte].decode("utf-8")
    
    # Extract parameters
    params = []
    params_node = node.child_by_field_name("parameters")
    if params_node:
        for child in params_node.children:
            if child.type in ["identifier", "required_parameter", "optional_parameter"]:
                param_name = source[child.start_byte:child.end_byte].decode("utf-8")
                params.append(Parameter(name=param_name))
    
    # Extract calls
    calls = []
    body = node.child_by_field_name("body")
    if body:
        for call_node in _find_nodes(body, ["call_expression"]):
            call = _extract_call(call_node, source)
            if call:
                calls.append(call)
    
    location = SourceLocation(
        start_line=node.start_point[0],
        end_line=node.end_point[0],
        start_col=node.start_point[1],
        end_col=node.end_point[1],
    )
    
    return CodeFunction(
        id=f"{file_path}::{class_name}.{name}",
        entity_type=EntityType.METHOD,
        name=name,
        file_path=file_path,
        location=location,
        parameters=params,
        parent_class=class_name,
        calls=calls,
    )


def _extract_function(node, source: bytes, file_path: str, file_id: str, parent_class: str | None) -> CodeFunction | None:
    """Extract standalone function."""
    name_node = node.child_by_field_name("name")
    if not name_node:
        # Anonymous function
        return None
    
    name = source[name_node.start_byte:name_node.end_byte].decode("utf-8")
    
    # Extract parameters
    params = []
    params_node = node.child_by_field_name("parameters")
    if params_node:
        for child in params_node.children:
            if child.type in ["identifier", "required_parameter", "optional_parameter"]:
                param_name = source[child.start_byte:child.end_byte].decode("utf-8")
                params.append(Parameter(name=param_name))
    
    # Extract calls
    calls = []
    body = node.child_by_field_name("body")
    if body:
        for call_node in _find_nodes(body, ["call_expression"]):
            call = _extract_call(call_node, source)
            if call:
                calls.append(call)
    
    location = SourceLocation(
        start_line=node.start_point[0],
        end_line=node.end_point[0],
        start_col=node.start_point[1],
        end_col=node.end_point[1],
    )
    
    return CodeFunction(
        id=f"{file_path}::{name}",
        entity_type=EntityType.FUNCTION,
        name=name,
        file_path=file_path,
        location=location,
        parameters=params,
        parent_class=parent_class,
        calls=calls,
    )


def _extract_call(node, source: bytes) -> Call | None:
    """Extract function call."""
    func_node = node.child_by_field_name("function")
    if not func_node:
        return None
    
    # Get the function name
    if func_node.type == "identifier":
        callee = source[func_node.start_byte:func_node.end_byte].decode("utf-8")
    elif func_node.type == "member_expression":
        # obj.method() -> get 'method'
        property_node = func_node.child_by_field_name("property")
        if property_node:
            callee = source[property_node.start_byte:property_node.end_byte].decode("utf-8")
        else:
            return None
    else:
        return None
    
    location = SourceLocation(
        start_line=node.start_point[0],
        end_line=node.end_point[0],
        start_col=node.start_point[1],
        end_col=node.end_point[1],
    )
    
    return Call(
        callee_name=callee,
        location=location,
    )


def _extract_import(node, source: bytes) -> Import | None:
    """Extract import statement."""
    # import { foo } from 'module'
    # import * as name from 'module'
    source_node = node.child_by_field_name("source")
    if not source_node:
        return None
    
    module = source[source_node.start_byte:source_node.end_byte].decode("utf-8").strip('"\'')
    
    # Extract imported names
    names = []
    clause = node.child_by_field_name("import_clause")
    if clause:
        for child in clause.children:
            if child.type == "identifier":
                names.append(source[child.start_byte:child.end_byte].decode("utf-8"))
    
    if not names:
        names = ["*"]
    
    location = SourceLocation(
        start_line=node.start_point[0],
        end_line=node.end_point[0],
        start_col=node.start_point[1],
        end_col=node.end_point[1],
    )
    
    return Import(
        module=module,
        imported_names=names,
        location=location,
    )

