"""Command-line interface for envdrift."""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path

from . import __version__
from .analyzer import analyze_project
from .config import load_config
from .dotenv import append_missing_keys
from .formatters import (
    format_diff_table,
    format_github,
    format_json,
    format_markdown,
    format_sarif,
    format_text,
)
from .scanner import scan_directory

_STARTER_CONFIG = """# envdrift configuration
# env = ".env"
# example = ".env.example"
ignore = []
ignore_paths = ["tests/*"]
strict = false
check_unused = true
"""


def _parse_ignore(raw: str | None) -> frozenset[str]:
    if not raw:
        return frozenset()
    return frozenset(part.strip() for part in raw.split(",") if part.strip())


def _resolve_optional_path(root: Path, cli_val: str | None, cfg_val: str | None) -> Path | None:
    chosen = cli_val or cfg_val
    if not chosen:
        return None
    candidate = Path(chosen)
    return candidate if candidate.is_absolute() else (root / candidate)


def _cmd_check(args: argparse.Namespace) -> int:
    root = Path(args.path).resolve()
    cfg = load_config(root)

    env_path = _resolve_optional_path(root, args.env, cfg.env_file)
    example_path = _resolve_optional_path(root, args.example, cfg.example_file)
    ignore_keys = cfg.ignore_keys | _parse_ignore(args.ignore)
    check_unused = False if args.no_unused else cfg.check_unused
    strict = bool(args.strict or cfg.strict)

    report = analyze_project(
        root=root,
        env_path=env_path,
        example_path=example_path,
        ignore_keys=ignore_keys,
        ignore_paths=cfg.ignore_paths,
        check_unused=check_unused,
    )

    if args.format == "json":
        print(format_json(report))
    elif args.format == "github":
        output = format_github(report)
        if output:
            print(output)
    elif args.format == "sarif":
        print(format_sarif(report))
    elif args.format == "markdown":
        print(format_markdown(report))
    else:
        print(format_text(report))

    return 1 if report.has_failures(strict=strict) else 0


def _cmd_scan(args: argparse.Namespace) -> int:
    root = Path(args.path).resolve()
    cfg = load_config(root)
    refs = scan_directory(root, ignore_paths=cfg.ignore_paths)

    if args.format == "json":
        payload = [
            {"key": r.key, "path": str(r.path), "line": r.line}
            for r in refs
        ]
        print(json.dumps(payload, indent=2))
        return 0

    if not refs:
        print("No environment variable references found.")
        return 0

    for ref in refs:
        print(f"{ref.key}\t{ref.path}:{ref.line}")
    return 0


def _cmd_diff(args: argparse.Namespace) -> int:
    root = Path(args.path).resolve()
    cfg = load_config(root)

    env_path = _resolve_optional_path(root, args.env, cfg.env_file)
    example_path = _resolve_optional_path(root, args.example, cfg.example_file)
    ignore_keys = cfg.ignore_keys | _parse_ignore(args.ignore)
    resolved_env = env_path or (root / ".env")

    report = analyze_project(
        root=root,
        env_path=env_path,
        example_path=example_path,
        ignore_keys=ignore_keys,
        ignore_paths=cfg.ignore_paths,
        check_unused=False,
    )

    if args.format == "json":
        example_set = set(report.example_keys)
        env_set = set(report.env_keys)
        all_keys = sorted(example_set | env_set | set(report.code_references.keys()))
        rows = [
            {
                "key": key,
                "in_example": key in example_set,
                "in_env": (key in env_set) if resolved_env.exists() else None,
                "code_references": len(report.code_references.get(key, [])),
            }
            for key in all_keys
        ]
        print(json.dumps(rows, indent=2))
        return 0

    print(format_diff_table(report, env_exists=resolved_env.exists()))
    return 0


def _cmd_sync(args: argparse.Namespace) -> int:
    root = Path(args.path).resolve()
    cfg = load_config(root)
    example_path = _resolve_optional_path(root, args.example, cfg.example_file) or (
        root / ".env.example"
    )
    ignore_keys = cfg.ignore_keys | _parse_ignore(args.ignore)

    report = analyze_project(
        root=root,
        example_path=example_path,
        ignore_keys=ignore_keys,
        ignore_paths=cfg.ignore_paths,
        check_unused=False,
    )
    missing = sorted(
        {
            f.key
            for f in report.findings
            if f.code == "undocumented_in_example"
        }
    )
    if not missing:
        print(f"{example_path.name} is already up to date.")
        return 0

    if args.dry_run:
        print("Keys to add:")
        for key in missing:
            print(f"  {key}=")
        return 0

    annotations: dict[str, list[str]] | None = None
    if args.annotate:
        annotations = {
            key: [f"{ref.path}:{ref.line}" for ref in report.code_references.get(key, [])]
            for key in missing
        }

    added = append_missing_keys(example_path, missing, annotations=annotations)
    print(f"Added {added} key(s) to {example_path}: {', '.join(missing)}")
    return 0


def _cmd_init(args: argparse.Namespace) -> int:
    root = Path(args.path).resolve()
    target = root / ".envdrift.toml"
    if target.exists() and not args.force:
        print(f"{target} already exists (pass --force to overwrite).", file=sys.stderr)
        return 1
    target.write_text(_STARTER_CONFIG, encoding="utf-8")
    print(f"Created {target}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    """Build the top-level CLI argument parser."""
    parser = argparse.ArgumentParser(
        prog="envdrift",
        description="Detect drift between .env, .env.example, and code references.",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )

    subparsers = parser.add_subparsers(dest="command", required=True)

    check_p = subparsers.add_parser("check", help="Check project for env drift and leaks.")
    check_p.add_argument("path", nargs="?", default=".", help="Project root directory.")
    check_p.add_argument("--env", help="Path to .env file (default: <path>/.env).")
    check_p.add_argument(
        "--example",
        help="Path to .env.example file (default: <path>/.env.example).",
    )
    check_p.add_argument("--ignore", help="Comma-separated list of variable names to ignore.")
    check_p.add_argument("--no-unused", action="store_true", help="Skip unused_in_code warnings.")
    check_p.add_argument("--strict", action="store_true", help="Exit with code 1 on warnings too.")
    check_p.add_argument(
        "--format",
        choices=("text", "json", "github", "sarif", "markdown"),
        default="text",
        help="Output format.",
    )
    check_p.set_defaults(func=_cmd_check)

    scan_p = subparsers.add_parser("scan", help="List environment variable references in code.")
    scan_p.add_argument("path", nargs="?", default=".", help="Project root directory.")
    scan_p.add_argument("--format", choices=("text", "json"), default="text", help="Output format.")
    scan_p.set_defaults(func=_cmd_scan)

    diff_p = subparsers.add_parser(
        "diff",
        help="Compare environment keys across .env.example, .env, and code.",
    )
    diff_p.add_argument("path", nargs="?", default=".", help="Project root directory.")
    diff_p.add_argument("--env", help="Path to .env file.")
    diff_p.add_argument("--example", help="Path to .env.example file.")
    diff_p.add_argument("--ignore", help="Comma-separated list of variable names to ignore.")
    diff_p.add_argument("--format", choices=("text", "json"), default="text", help="Output format.")
    diff_p.set_defaults(func=_cmd_diff)

    sync_p = subparsers.add_parser("sync", help="Append undocumented code keys to .env.example.")
    sync_p.add_argument("path", nargs="?", default=".", help="Project root directory.")
    sync_p.add_argument("--example", help="Path to .env.example file.")
    sync_p.add_argument("--ignore", help="Comma-separated list of variable names to ignore.")
    sync_p.add_argument("--dry-run", action="store_true", help="Show keys without modifying files.")
    sync_p.add_argument(
        "--annotate",
        action="store_true",
        help="Add comments showing where each synced variable is referenced.",
    )
    sync_p.set_defaults(func=_cmd_sync)

    init_p = subparsers.add_parser("init", help="Create a starter .envdrift.toml file.")
    init_p.add_argument("path", nargs="?", default=".", help="Project root directory.")
    init_p.add_argument("--force", action="store_true", help="Overwrite existing .envdrift.toml.")
    init_p.set_defaults(func=_cmd_init)

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point returning process exit code."""
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    sys.exit(main())
