"""Static codebase scanner for environment variable references."""

from __future__ import annotations

import ast
import re
from dataclasses import dataclass
from fnmatch import fnmatch
from pathlib import Path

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
        "target",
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
    re.compile(r"""\bDeno\.env\.get\(\s*['"]([A-Za-z_][A-Za-z0-9_]*)['"]\s*\)"""),
    re.compile(r"\bBun\.env\.([A-Za-z_][A-Za-z0-9_]*)\b"),
    re.compile(r"""\bBun\.env\[['"]([A-Za-z_][A-Za-z0-9_]*)['"]\]"""),
)
_GO_ENV_PATTERNS = (
    re.compile(r"""\bos\.(?:Getenv|LookupEnv)\(\s*"([A-Za-z_][A-Za-z0-9_]*)"\s*\)"""),
)
_RUST_ENV_PATTERNS = (
    re.compile(
        r"""\b(?:std::)?env::(?:var|var_os)\(\s*"([A-Za-z_][A-Za-z0-9_]*)"\s*\)"""
    ),
    re.compile(r"""\b(?:option_env|env)!\(\s*"([A-Za-z_][A-Za-z0-9_]*)"\s*\)"""),
)
_COMPOSE_INTERP_RE = re.compile(
    r"(?<!\$)\$\{([A-Za-z_][A-Za-z0-9_]*)(?:[:?\-+][^}]*)?\}"
)
_COMPOSE_PASSTHROUGH_RE = re.compile(
    r"^\s*-\s+([A-Za-z_][A-Za-z0-9_]*)\s*(?:#.*)?$"
)
_DOCKERFILE_ARG_RE = re.compile(
    r"^\s*ARG\s+([A-Za-z_][A-Za-z0-9_]*)(?:\s*=\s*)?$"
)
_DOCKER_BUILTIN_ARGS = frozenset(
    {
        "BUILDARCH",
        "BUILDOS",
        "BUILDPLATFORM",
        "BUILDVARIANT",
        "FTP_PROXY",
        "HTTPS_PROXY",
        "HTTP_PROXY",
        "NO_PROXY",
        "TARGETARCH",
        "TARGETOS",
        "TARGETPLATFORM",
        "TARGETVARIANT",
    }
)
_SUPPRESS_RE = re.compile(
    r"(?:#|//)\s*envdrift:\s*ignore(?:\s*=\s*([A-Za-z0-9_,\s]+))?",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class EnvReference:
    """A single occurrence of an environment variable reference in source code."""

    key: str
    path: Path
    line: int


def _is_line_suppressed(line_text: str, key: str) -> bool:
    match = _SUPPRESS_RE.search(line_text)
    if not match:
        return False
    specific = match.group(1)
    if not specific:
        return True
    ignored = {part.strip() for part in specific.split(",") if part.strip()}
    return key in ignored


def _filter_suppressed(refs: list[EnvReference], lines: list[str]) -> list[EnvReference]:
    kept: list[EnvReference] = []
    for ref in refs:
        if 1 <= ref.line <= len(lines) and _is_line_suppressed(lines[ref.line - 1], ref.key):
            continue
        kept.append(ref)
    return kept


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
        is_env_call = False
        if isinstance(node.func, ast.Name) and node.func.id in self.getenv_aliases:
            is_env_call = True
        elif isinstance(node.func, ast.Attribute):
            if (
                node.func.attr == "getenv"
                and isinstance(node.func.value, ast.Name)
                and node.func.value.id in self.os_aliases
            ):
                is_env_call = True
            elif node.func.attr in {"get", "pop", "setdefault"} and self._is_environ_expr(
                node.func.value
            ):
                is_env_call = True

        if is_env_call:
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

    def visit_Compare(self, node: ast.Compare) -> None:
        if (
            isinstance(node.left, ast.Constant)
            and isinstance(node.left.value, str)
            and len(node.ops) == 1
            and isinstance(node.ops[0], ast.In | ast.NotIn)
            and len(node.comparators) == 1
            and self._is_environ_expr(node.comparators[0])
        ):
            self._record(node.left.value, node)
        self.generic_visit(node)


def scan_python_source(text: str, file_path: Path) -> list[EnvReference]:
    """Scan a Python source string using the stdlib AST."""
    try:
        tree = ast.parse(text, filename=str(file_path))
    except SyntaxError:
        return []
    visitor = _PythonEnvVisitor(file_path)
    visitor.visit(tree)
    return _filter_suppressed(visitor.references, text.splitlines())


def _scan_regex_source(
    text: str,
    file_path: Path,
    patterns: tuple[re.Pattern[str], ...],
) -> list[EnvReference]:
    refs: list[EnvReference] = []
    for line_no, line in enumerate(text.splitlines(), start=1):
        for pattern in patterns:
            for match in pattern.finditer(line):
                key = match.group(1)
                if not _is_line_suppressed(line, key):
                    refs.append(EnvReference(key=key, path=file_path, line=line_no))
    return refs


def scan_js_source(text: str, file_path: Path) -> list[EnvReference]:
    """Scan JavaScript/TypeScript source text for env references."""
    return _scan_regex_source(text, file_path, _JS_ENV_PATTERNS)


def scan_go_source(text: str, file_path: Path) -> list[EnvReference]:
    """Scan Go source text for os.Getenv / os.LookupEnv references."""
    return _scan_regex_source(text, file_path, _GO_ENV_PATTERNS)


def scan_rust_source(text: str, file_path: Path) -> list[EnvReference]:
    """Scan Rust source text for std::env / env! / option_env! references."""
    return _scan_regex_source(text, file_path, _RUST_ENV_PATTERNS)


def scan_compose_source(text: str, file_path: Path) -> list[EnvReference]:
    """Scan Docker Compose YAML for ${VAR} interpolations and pass-through env entries."""
    refs: list[EnvReference] = []
    in_environment = False
    env_indent = 0

    for line_no, line in enumerate(text.splitlines(), start=1):
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue

        indent = len(line) - len(line.lstrip())
        if re.match(r"^\s*environment\s*:\s*(?:#.*)?$", line):
            in_environment = True
            env_indent = indent
        elif in_environment and indent <= env_indent and not stripped.startswith("-"):
            in_environment = False

        for match in _COMPOSE_INTERP_RE.finditer(line):
            key = match.group(1)
            if not _is_line_suppressed(line, key):
                refs.append(EnvReference(key=key, path=file_path, line=line_no))

        if in_environment:
            pass_match = _COMPOSE_PASSTHROUGH_RE.match(line)
            if pass_match:
                key = pass_match.group(1)
                if not _is_line_suppressed(line, key):
                    refs.append(EnvReference(key=key, path=file_path, line=line_no))

    return refs


def scan_dockerfile_source(text: str, file_path: Path) -> list[EnvReference]:
    """Scan a Dockerfile for required ARG declarations without defaults."""
    refs: list[EnvReference] = []
    for line_no, line in enumerate(text.splitlines(), start=1):
        match = _DOCKERFILE_ARG_RE.match(line)
        if not match:
            continue
        key = match.group(1)
        if key in _DOCKER_BUILTIN_ARGS:
            continue
        if not _is_line_suppressed(line, key):
            refs.append(EnvReference(key=key, path=file_path, line=line_no))
    return refs


def _is_compose_file(path: Path) -> bool:
    name = path.name.lower()
    return (
        name.startswith(("docker-compose", "compose"))
        and path.suffix.lower() in {".yml", ".yaml"}
    )


def _is_dockerfile(path: Path) -> bool:
    name = path.name.lower()
    return name == "dockerfile" or name.startswith("dockerfile.") or name.endswith(".dockerfile")


def _matches_ignored_path(rel_path: Path, ignore_paths: tuple[str, ...]) -> bool:
    posix = rel_path.as_posix()
    for pattern in ignore_paths:
        cleaned = pattern.strip().lstrip("./")
        if not cleaned:
            continue
        if posix == cleaned or posix.startswith(f"{cleaned.rstrip('/')}/"):
            return True
        if fnmatch(posix, cleaned):
            return True
    return False


def scan_directory(
    root: Path,
    ignored_dirs: frozenset[str] = DEFAULT_IGNORED_DIRS,
    ignore_paths: tuple[str, ...] = (),
) -> list[EnvReference]:
    """Recursively scan a project directory for environment variable references."""
    refs: list[EnvReference] = []
    supported_exts = {".py", ".go", ".rs", *_JS_EXTS}

    for path in sorted(root.rglob("*")):
        rel_path = path.relative_to(root)
        if any(part in ignored_dirs for part in rel_path.parts):
            continue
        if ignore_paths and _matches_ignored_path(rel_path, ignore_paths):
            continue
        if not path.is_file():
            continue

        suffix = path.suffix.lower()
        is_compose = _is_compose_file(path)
        is_docker = _is_dockerfile(path)
        if suffix not in supported_exts and not is_compose and not is_docker:
            continue

        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue

        if suffix == ".py":
            refs.extend(scan_python_source(text, rel_path))
        elif suffix == ".go":
            refs.extend(scan_go_source(text, rel_path))
        elif suffix == ".rs":
            refs.extend(scan_rust_source(text, rel_path))
        elif is_compose:
            refs.extend(scan_compose_source(text, rel_path))
        elif is_docker:
            refs.extend(scan_dockerfile_source(text, rel_path))
        else:
            refs.extend(scan_js_source(text, rel_path))

    return refs
