from __future__ import annotations

import ast
from pathlib import Path

_MCP_PACKAGE = Path(__file__).parents[1] / "manju_backend" / "mcp"
_FORBIDDEN_PREFIXES = (
    "manju_backend.api",
    "manju_backend.application",
    "manju_backend.composition",
    "manju_backend.ports",
    "manju_database",
    "neo4j",
    "psycopg",
)


def test_mcp_gateway_has_no_in_process_backend_dependencies() -> None:
    """Keep the API as the sole boundary between MCP and Manju internals."""

    violations: list[str] = []
    for path in sorted(_MCP_PACKAGE.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            for module in _imported_modules(node, path=path):
                if _is_forbidden(module):
                    relative_path = path.relative_to(_MCP_PACKAGE)
                    violations.append(f"{relative_path}:{node.lineno} imports {module}")

    assert violations == [], "MCP must consume Manju only over HTTP: " + ", ".join(violations)


def _imported_modules(node: ast.AST, *, path: Path) -> tuple[str, ...]:
    if isinstance(node, ast.Import):
        return tuple(alias.name for alias in node.names)
    if isinstance(node, ast.ImportFrom):
        package = _containing_package(path)
        if node.level:
            parent_count = node.level - 1
            base = package[: len(package) - parent_count]
        else:
            base = ()
        module = (*base, *(node.module or "").split("."))
        module = tuple(part for part in module if part)
        imported = [".".join(module)] if module else []
        imported.extend(".".join((*module, alias.name)) for alias in node.names)
        return tuple(imported)
    if isinstance(node, ast.Call) and node.args and isinstance(node.args[0], ast.Constant):
        requested = node.args[0].value
        if isinstance(requested, str) and (
            isinstance(node.func, ast.Name)
            and node.func.id in {"__import__", "import_module"}
            or isinstance(node.func, ast.Attribute)
            and node.func.attr == "import_module"
        ):
            return (f"<dynamic>:{requested}",)
    return ()


def _containing_package(path: Path) -> tuple[str, ...]:
    project_root = _MCP_PACKAGE.parents[1]
    module_parts = path.relative_to(project_root).with_suffix("").parts
    return tuple(module_parts[:-1])


def _is_forbidden(module: str) -> bool:
    if module.startswith("<dynamic>:"):
        return True
    return any(
        module == prefix or module.startswith(f"{prefix}.") for prefix in _FORBIDDEN_PREFIXES
    )
