"""Parser and formatter for .env and .env.example files."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

_LINE_RE = re.compile(r"^(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*)$")
_TYPE_RE = re.compile(r"@type\s*=\s*([^\s#]+)", re.IGNORECASE)


@dataclass(frozen=True)
class EnvEntry:
    """Represents a single variable assignment in an env file."""

    key: str
    value: str
    line: int
    required: bool = True
    ignored: bool = False
    value_type: str | None = None


@dataclass(frozen=True)
class DuplicateKey:
    """Represents a duplicate variable declaration in an env file."""

    key: str
    first_line: int
    duplicate_line: int


@dataclass(frozen=True)
class ParsedEnv:
    """Detailed parse result for a dotenv file."""

    entries: dict[str, EnvEntry]
    duplicates: list[DuplicateKey]


def _split_value_and_comment(raw_value: str) -> tuple[str, str]:
    """Split an env assignment value from an unquoted inline comment."""
    in_single = False
    in_double = False
    escaped = False
    for idx, ch in enumerate(raw_value):
        if escaped:
            escaped = False
            continue
        if ch == "\\" and in_double:
            escaped = True
            continue
        if ch == "'" and not in_double:
            in_single = not in_single
        elif ch == '"' and not in_single:
            in_double = not in_double
        elif ch == "#" and not in_single and not in_double:
            if idx == 0 or raw_value[idx - 1].isspace():
                return raw_value[:idx].rstrip(), raw_value[idx:]
    return raw_value.strip(), ""


def _unquote(value: str) -> str:
    """Remove surrounding single or double quotes if present."""
    if len(value) >= 2 and value[0] == value[-1] and value[0] in ('"', "'"):
        inner = value[1:-1]
        if value[0] == '"':
            inner = (
                inner.replace(r"\n", "\n")
                .replace(r"\t", "\t")
                .replace(r"\"", '"')
                .replace(r"\\", "\\")
            )
        return inner
    return value


def parse_env_text_detailed(text: str) -> ParsedEnv:
    """Parse dotenv content into entries plus duplicate-key diagnostics."""
    entries: dict[str, EnvEntry] = {}
    duplicates: list[DuplicateKey] = []
    pending_optional = False
    pending_ignore = False
    pending_type: str | None = None

    for line_no, raw_line in enumerate(text.splitlines(), start=1):
        stripped = raw_line.strip()
        if not stripped:
            pending_optional = False
            pending_ignore = False
            pending_type = None
            continue
        if stripped.startswith("#"):
            lowered = stripped.lower()
            if "@optional" in lowered:
                pending_optional = True
            elif "@required" in lowered:
                pending_optional = False
            if "envdrift: ignore" in lowered:
                pending_ignore = True
            type_match = _TYPE_RE.search(stripped)
            if type_match:
                pending_type = type_match.group(1).strip()
            continue

        match = _LINE_RE.match(stripped)
        if not match:
            pending_optional = False
            pending_ignore = False
            pending_type = None
            continue

        key, raw_val = match.group(1), match.group(2)
        cleaned, inline_comment = _split_value_and_comment(raw_val)
        value = _unquote(cleaned)
        line_ignored = pending_ignore or ("envdrift: ignore" in inline_comment.lower())
        inline_type_match = _TYPE_RE.search(inline_comment) if inline_comment else None
        resolved_type = inline_type_match.group(1).strip() if inline_type_match else pending_type

        if key in entries:
            duplicates.append(
                DuplicateKey(
                    key=key,
                    first_line=entries[key].line,
                    duplicate_line=line_no,
                )
            )

        entries[key] = EnvEntry(
            key=key,
            value=value,
            line=line_no,
            required=not pending_optional,
            ignored=line_ignored,
            value_type=resolved_type,
        )
        pending_optional = False
        pending_ignore = False
        pending_type = None

    return ParsedEnv(entries=entries, duplicates=duplicates)


def parse_env_text(text: str) -> dict[str, EnvEntry]:
    """Parse dotenv content into a mapping of variable name to EnvEntry."""
    return parse_env_text_detailed(text).entries


def parse_env_file_detailed(path: Path) -> ParsedEnv:
    """Read and parse a dotenv file with duplicate diagnostics."""
    return parse_env_text_detailed(path.read_text(encoding="utf-8"))


def parse_env_file(path: Path) -> dict[str, EnvEntry]:
    """Read and parse a dotenv file from disk."""
    return parse_env_text(path.read_text(encoding="utf-8"))


def append_missing_keys(
    path: Path,
    keys: list[str],
    annotations: dict[str, list[str]] | None = None,
) -> int:
    """Append missing keys with empty placeholders to an env template file."""
    existing = parse_env_file(path) if path.exists() else {}
    to_add = [k for k in keys if k not in existing]
    if not to_add:
        return 0

    existing_text = path.read_text(encoding="utf-8") if path.exists() else ""
    prefix = ""
    if existing_text and not existing_text.endswith("\n"):
        prefix = "\n"

    chunks: list[str] = []
    for key in to_add:
        if annotations and key in annotations and annotations[key]:
            locs = ", ".join(annotations[key][:3])
            chunks.append(f"# referenced in {locs}\n")
        chunks.append(f"{key}=\n")

    path.write_text(f"{existing_text}{prefix}{''.join(chunks)}", encoding="utf-8")
    return len(to_add)
