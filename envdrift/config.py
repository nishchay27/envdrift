"""Configuration loading for envdrift from .envdrift.toml or pyproject.toml."""

from __future__ import annotations

import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class EnvDriftConfig:
    """Resolved project configuration for envdrift."""

    env_file: str | None = None
    example_file: str | None = None
    ignore_keys: frozenset[str] = field(default_factory=frozenset)
    ignore_paths: tuple[str, ...] = ()
    strict: bool = False
    check_unused: bool = True


def _as_str_tuple(raw: Any) -> tuple[str, ...]:
    if isinstance(raw, list):
        return tuple(str(item).strip() for item in raw if str(item).strip())
    return ()


def _parse_config_table(table: dict[str, Any]) -> EnvDriftConfig:
    env_file = table.get("env")
    example_file = table.get("example")
    ignore_keys = frozenset(_as_str_tuple(table.get("ignore")))
    ignore_paths = _as_str_tuple(table.get("ignore_paths"))
    strict = bool(table.get("strict", False))
    check_unused = bool(table.get("check_unused", True))

    return EnvDriftConfig(
        env_file=str(env_file) if isinstance(env_file, str) and env_file.strip() else None,
        example_file=(
            str(example_file)
            if isinstance(example_file, str) and example_file.strip()
            else None
        ),
        ignore_keys=ignore_keys,
        ignore_paths=ignore_paths,
        strict=strict,
        check_unused=check_unused,
    )


def load_config(root: Path) -> EnvDriftConfig:
    """Load envdrift configuration from .envdrift.toml or pyproject.toml."""
    standalone = root / ".envdrift.toml"
    if standalone.is_file():
        with standalone.open("rb") as fh:
            data = tomllib.load(fh)
        if isinstance(data, dict):
            return _parse_config_table(data)

    pyproject = root / "pyproject.toml"
    if pyproject.is_file():
        with pyproject.open("rb") as fh:
            data = tomllib.load(fh)
        tool = data.get("tool")
        if isinstance(tool, dict):
            envdrift_cfg = tool.get("envdrift")
            if isinstance(envdrift_cfg, dict):
                return _parse_config_table(envdrift_cfg)

    return EnvDriftConfig()
