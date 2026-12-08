"""The front ends import everything at the top of the module."""
import ast
from pathlib import Path

import pytest

SOURCE = Path(__file__).resolve().parent.parent / "src" / "trigwire"
FRONT_ENDS = ["cli.py", "mcp_server.py"]


def _imports_inside_functions(tree: ast.Module) -> list[int]:
    functions = [node for node in ast.walk(tree) if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))]
    return [
        inner.lineno
        for function in functions
        for inner in ast.walk(function)
        if isinstance(inner, (ast.Import, ast.ImportFrom))
    ]


def _dynamic_import_calls(tree: ast.Module) -> list[int]:
    return [
        node.lineno
        for node in ast.walk(tree)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "__import__"
    ]


@pytest.mark.parametrize("module", FRONT_ENDS)
def test_no_import_inside_a_function(module):
    tree = ast.parse((SOURCE / module).read_text(encoding="utf-8"))
    assert _imports_inside_functions(tree) == []


@pytest.mark.parametrize("module", FRONT_ENDS)
def test_no_dynamic_import_call(module):
    tree = ast.parse((SOURCE / module).read_text(encoding="utf-8"))
    assert _dynamic_import_calls(tree) == []


@pytest.mark.parametrize("module", FRONT_ENDS)
def test_no_semicolon_joined_statements(module):
    tree = ast.parse((SOURCE / module).read_text(encoding="utf-8"))
    statement_lines = [node.lineno for node in ast.walk(tree) if isinstance(node, ast.stmt)]
    assert len(statement_lines) == len(set(statement_lines))


def test_mcp_server_imports_no_unused_asyncio_or_sys():
    tree = ast.parse((SOURCE / "mcp_server.py").read_text(encoding="utf-8"))
    imported = {alias.name for node in ast.walk(tree) if isinstance(node, ast.Import) for alias in node.names}
    assert imported.isdisjoint({"asyncio", "sys"})
