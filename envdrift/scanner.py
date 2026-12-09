"""Static codebase scanner for environment variable references."""

from __future__ import annotations

import ast
from dataclasses import dataclass
from pathlib import Path
import re

DEFAULT_IGNORED_DIRS = frozenset(
    {
        ".git",
        ".hg",
        ".svn",
        ".venv",
        "venv",
        "env",
        "node_modules",
        "__pycache__",
        ".pytest_cache",
        ".mypy_cache",
        ".ruff_cache",
        "dist",
        "build",
        ".next",
        ".nuxt",
        "coverage",
    }
)

_JS_EXTS = frozenset({".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".mts", ".cts"})
_JS_ENV_PATTERNS = (
    re.compile(r"\bprocess\.env\.([A-Za-z_][A-Za-z0-9_]*)\b"),
    re.compile(r"""\bprocess\.env\[['"]([A-Za-z_][A-Za-z0-9_]*)['"]\]"""),
    re.compile(r"\bimport\.meta\.env\.([A-Za-z_][A-Za-z0-9_]*)\b"),
)


@dataclass(frozen=True)
class EnvReference:
    """A single occurrence of an environment variable reference in source code."""

    key: str
    path: Path
    line: int


class _PythonEnvVisitor(ast.NodeVisitor):
    """AST visitor extracting os.getenv / os.environ references from Python source."""

    def __init__(self, file_path: Path) -> None:
        self.file_path = file_path
        self.references: list[EnvReference] = []
        self.os_aliases: set[str] = {"os"}
        self.environ_aliases: set[str] = set()
        self.getenv_aliases: set[str] = set()

    def _record(self, key: str, node: ast.AST) -> None:
        if key:
            self.references.append(
                EnvReference(
                    key=key,
                    path=self.file_path,
                    line=getattr(node, "lineno", 1),
                )
            )

    def _is_environ_expr(self, node: ast.AST) -> bool:
        if isinstance(node, ast.Name) and node.id in self.environ_aliases:
            return True
        if (
            isinstance(node, ast.Attribute)
            and node.attr == "environ"
            and isinstance(node.value, ast.Name)
            and node.value.id in self.os_aliases
        ):
            return True
        return False

    def visit_Import(self, node: ast.Import) -> None:
        for alias in node.names:
            if alias.name == "os":
                self.os_aliases.add(alias.asname or "os")
        self.generic_visit(node)

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        if node.module == "os":
            for alias in node.names:
                bound = alias.asname or alias.name
                if alias.name == "environ":
                    self.environ_aliases.add(bound)
                elif alias.name == "getenv":
                    self.getenv_aliases.add(bound)
        self.generic_visit(node)

    def visit_Call(self, node: ast.Call) -> None:
        is_getenv = False
        if isinstance(node.func, ast.Name) and node.func.id in self.getenv_aliases:
            is_getenv = True
        elif isinstance(node.func, ast.Attribute):
            if (
                node.func.attr == "getenv"
                and isinstance(node.func.value, ast.Name)
                and node.func.value.id in self.os_aliases
            ):
                is_getenv = True
            elif node.func.attr in {"get", "pop"} and self._is_environ_expr(node.func.value):
                is_getenv = True

        if is_getenv:
            key_node: ast.AST | None = None
            if node.args:
                key_node = node.args[0]
            else:
                for kw in node.keywords:
                    if kw.arg == "key":
                        key_node = kw.value
                        break
            if isinstance(key_node, ast.Constant) and isinstance(key_node.value, str):
                self._record(key_node.value, node)

        self.generic_visit(node)

    def visit_Subscript(self, node: ast.Subscript) -> None:
        if self._is_environ_expr(node.value):
            if isinstance(node.slice, ast.Constant) and isinstance(node.slice.value, str):
                self._record(node.slice.value, node)
        self.generic_visit(node)


def scan_python_source(text: str, file_path: Path) -> list[EnvReference]:
    """Scan a Python source string using the stdlib AST."""
    try:
        tree = ast.parse(text, filename=str(file_path))
    except SyntaxError:
        return []
    visitor = _PythonEnvVisitor(file_path)
    visitor.visit(tree)
    return visitor.references


def scan_js_source(text: str, file_path: Path) -> list[EnvReference]:
    """Scan JavaScript/TypeScript source text for process.env / import.meta.env."""
    refs: list[EnvReference] = []
    for line_no, line in enumerate(text.splitlines(), start=1):
        for pattern in _JS_ENV_PATTERNS:
            for match in pattern.finditer(line):
                refs.append(EnvReference(key=match.group(1), path=file_path, line=line_no))
    return refs


def scan_directory(
    root: Path,
    ignored_dirs: frozenset[str] = DEFAULT_IGNORED_DIRS,
) -> list[EnvReference]:
    """Recursively scan a project directory for environment variable references."""
    refs: list[EnvReference] = []
    for path in sorted(root.rglob("*")):
        if any(part in ignored_dirs for part in path.relative_to(root).parts):
            continue
        if not path.is_file():
            continue
        suffix = path.suffix.lower()
        if suffix not in {".py", *_JS_EXTS}:
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue

        rel_path = path.relative_to(root)
        if suffix == ".py":
            refs.extend(scan_python_source(text, rel_path))
        else:
            refs.extend(scan_js_source(text, rel_path))

    return refs
