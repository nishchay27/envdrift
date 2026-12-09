"""Command-line interface for envdrift."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Sequence

from . import __version__
from .analyzer import AnalysisReport, analyze_project
from .dotenv import append_missing_keys
from .scanner import scan_directory


def _format_text(report: AnalysisReport) -> str:
    if not report.findings:
        return (
            f"OK: no drift detected "
            f"({len(report.example_keys)} example keys, "
            f"{len(report.code_references)} referenced in code)."
        )

    lines = []
    for finding in report.findings:
        loc = f"{finding.path}:{finding.line}" if finding.path and finding.line else (finding.path or "-")
        lines.append(f"[{finding.severity.upper()}] {finding.code} ({loc}): {finding.message}")
    lines.append(
        f"\nSummary: {report.error_count} error(s), {report.warning_count} warning(s)."
    )
    return "\n".join(lines)


def _format_json(report: AnalysisReport) -> str:
    payload = {
        "errors": report.error_count,
        "warnings": report.warning_count,
        "example_keys": report.example_keys,
        "env_keys": report.env_keys,
        "findings": [f.to_dict() for f in report.findings],
    }
    return json.dumps(payload, indent=2)


def _format_github(report: AnalysisReport) -> str:
    lines = []
    for finding in report.findings:
        level = "error" if finding.severity == "error" else "warning"
        attrs = []
        if finding.path:
            attrs.append(f"file={finding.path}")
        if finding.line is not None:
            attrs.append(f"line={finding.line}")
        attr_str = f" {','.join(attrs)}" if attrs else ""
        lines.append(f"::{level}{attr_str}::[{finding.code}] {finding.message}")
    return "\n".join(lines)


def _parse_ignore(raw: str | None) -> frozenset[str]:
    if not raw:
        return frozenset()
    return frozenset(part.strip() for part in raw.split(",") if part.strip())


def _cmd_check(args: argparse.Namespace) -> int:
    root = Path(args.path).resolve()
    env_path = Path(args.env).resolve() if args.env else None
    example_path = Path(args.example).resolve() if args.example else None

    report = analyze_project(
        root=root,
        env_path=env_path,
        example_path=example_path,
        ignore_keys=_parse_ignore(args.ignore),
        check_unused=not args.no_unused,
    )

    if args.format == "json":
        print(_format_json(report))
    elif args.format == "github":
        output = _format_github(report)
        if output:
            print(output)
    else:
        print(_format_text(report))

    return 1 if report.has_failures(strict=args.strict) else 0


def _cmd_scan(args: argparse.Namespace) -> int:
    root = Path(args.path).resolve()
    refs = scan_directory(root)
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


def _cmd_sync(args: argparse.Namespace) -> int:
    root = Path(args.path).resolve()
    example_path = Path(args.example).resolve() if args.example else (root / ".env.example")
    report = analyze_project(
        root=root,
        example_path=example_path,
        ignore_keys=_parse_ignore(args.ignore),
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

    added = append_missing_keys(example_path, missing)
    print(f"Added {added} key(s) to {example_path}: {', '.join(missing)}")
    return 0


def build_parser() -> argparse.ArgumentParser:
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
    check_p.add_argument("--example", help="Path to .env.example file (default: <path>/.env.example).")
    check_p.add_argument("--ignore", help="Comma-separated list of variable names to ignore.")
    check_p.add_argument("--no-unused", action="store_true", help="Skip unused_in_code warnings.")
    check_p.add_argument("--strict", action="store_true", help="Exit with code 1 on warnings too.")
    check_p.add_argument(
        "--format",
        choices=("text", "json", "github"),
        default="text",
        help="Output format.",
    )
    check_p.set_defaults(func=_cmd_check)

    scan_p = subparsers.add_parser("scan", help="List environment variable references in code.")
    scan_p.add_argument("path", nargs="?", default=".", help="Project root directory.")
    scan_p.add_argument("--format", choices=("text", "json"), default="text", help="Output format.")
    scan_p.set_defaults(func=_cmd_scan)

    sync_p = subparsers.add_parser("sync", help="Append undocumented code keys to .env.example.")
    sync_p.add_argument("path", nargs="?", default=".", help="Project root directory.")
    sync_p.add_argument("--example", help="Path to .env.example file.")
    sync_p.add_argument("--ignore", help="Comma-separated list of variable names to ignore.")
    sync_p.add_argument("--dry-run", action="store_true", help="Show keys without modifying files.")
    sync_p.set_defaults(func=_cmd_sync)

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    sys.exit(main())
