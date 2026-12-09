"""Parser and formatter for .env and .env.example files."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import re

_LINE_RE = re.compile(
    r"^(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*)$"
)


@dataclass(frozen=True)
class EnvEntry:
    """Represents a single variable assignment in an env file."""

    key: str
    value: str
    line: int
    required: bool = True


def _strip_inline_comment(raw_value: str) -> str:
    """Strip unquoted inline comments from an env value."""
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
                return raw_value[:idx].rstrip()
    return raw_value.strip()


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


def parse_env_text(text: str) -> dict[str, EnvEntry]:
    """Parse dotenv content into a mapping of variable name to EnvEntry."""
    entries: dict[str, EnvEntry] = {}
    pending_optional = False

    for line_no, raw_line in enumerate(text.splitlines(), start=1):
        stripped = raw_line.strip()
        if not stripped:
            pending_optional = False
            continue
        if stripped.startswith("#"):
            lowered = stripped.lower()
            if "@optional" in lowered:
                pending_optional = True
            elif "@required" in lowered:
                pending_optional = False
            continue

        match = _LINE_RE.match(stripped)
        if not match:
            pending_optional = False
            continue

        key, raw_val = match.group(1), match.group(2)
        cleaned = _strip_inline_comment(raw_val)
        value = _unquote(cleaned)
        entries[key] = EnvEntry(
            key=key,
            value=value,
            line=line_no,
            required=not pending_optional,
        )
        pending_optional = False

    return entries


def parse_env_file(path: Path) -> dict[str, EnvEntry]:
    """Read and parse a dotenv file from disk."""
    return parse_env_text(path.read_text(encoding="utf-8"))


def append_missing_keys(path: Path, keys: list[str]) -> int:
    """Append missing keys with empty placeholders to an env template file."""
    existing = parse_env_file(path) if path.exists() else {}
    to_add = [k for k in keys if k not in existing]
    if not to_add:
        return 0

    existing_text = path.read_text(encoding="utf-8") if path.exists() else ""
    prefix = ""
    if existing_text and not existing_text.endswith("\n"):
        prefix = "\n"

    addition = "".join(f"{key}=\n" for key in to_add)
    path.write_text(f"{existing_text}{prefix}{addition}", encoding="utf-8")
    return len(to_add)
