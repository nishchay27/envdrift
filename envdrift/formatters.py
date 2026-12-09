"""Output formatters for envdrift reports."""

from __future__ import annotations

import json

from . import __version__
from .analyzer import AnalysisReport


def format_text(report: AnalysisReport) -> str:
    """Format an AnalysisReport for terminal output."""
    if not report.findings:
        return (
            "OK: no drift detected "
            f"({len(report.example_keys)} example keys, "
            f"{len(report.code_references)} referenced in code)."
        )

    lines: list[str] = []
    has_undocumented = False
    for finding in report.findings:
        if finding.code == "undocumented_in_example":
            has_undocumented = True
        loc = (
            f"{finding.path}:{finding.line}"
            if finding.path and finding.line
            else (finding.path or "-")
        )
        lines.append(f"[{finding.severity.upper()}] {finding.code} ({loc}): {finding.message}")

    lines.append(f"\nSummary: {report.error_count} error(s), {report.warning_count} warning(s).")
    if has_undocumented:
        lines.append("Tip: run 'envdrift sync' to add undocumented keys to .env.example.")
    return "\n".join(lines)


def format_json(report: AnalysisReport) -> str:
    """Format an AnalysisReport as JSON."""
    payload = {
        "errors": report.error_count,
        "warnings": report.warning_count,
        "example_keys": report.example_keys,
        "env_keys": report.env_keys,
        "findings": [f.to_dict() for f in report.findings],
    }
    return json.dumps(payload, indent=2)


def format_github(report: AnalysisReport) -> str:
    """Format an AnalysisReport as GitHub Actions workflow commands."""
    lines: list[str] = []
    for finding in report.findings:
        level = "error" if finding.severity == "error" else "warning"
        attrs: list[str] = []
        if finding.path:
            attrs.append(f"file={finding.path}")
        if finding.line is not None:
            attrs.append(f"line={finding.line}")
        attr_str = f" {','.join(attrs)}" if attrs else ""
        lines.append(f"::{level}{attr_str}::[{finding.code}] {finding.message}")
    return "\n".join(lines)


def format_markdown(report: AnalysisReport) -> str:
    """Format an AnalysisReport as a Markdown summary suitable for PR comments."""
    if not report.findings:
        return (
            "### envdrift: OK\n\n"
            f"No drift detected ({len(report.example_keys)} example keys, "
            f"{len(report.code_references)} referenced in code)."
        )

    lines = [
        f"### envdrift: {report.error_count} error(s), {report.warning_count} warning(s)",
        "",
        "| Severity | Rule | Key | Location | Details |",
        "| --- | --- | --- | --- | --- |",
    ]
    for finding in report.findings:
        loc = (
            f"`{finding.path}:{finding.line}`"
            if finding.path and finding.line
            else (f"`{finding.path}`" if finding.path else "-")
        )
        msg = finding.message.replace("|", "\\|")
        lines.append(
            f"| {finding.severity} | `{finding.code}` | `{finding.key}` | {loc} | {msg} |"
        )
    return "\n".join(lines)


def format_sarif(report: AnalysisReport) -> str:
    """Format an AnalysisReport as SARIF 2.1.0 for code scanning."""
    results: list[dict[str, object]] = []
    seen_rules: dict[str, dict[str, object]] = {}

    for finding in report.findings:
        if finding.code not in seen_rules:
            seen_rules[finding.code] = {
                "id": finding.code,
                "shortDescription": {"text": finding.code.replace("_", " ").capitalize()},
            }

        region: dict[str, int] = {"startLine": finding.line or 1}
        location: dict[str, object] = {
            "physicalLocation": {
                "artifactLocation": {"uri": finding.path or ".env.example"},
                "region": region,
            }
        }
        results.append(
            {
                "ruleId": finding.code,
                "level": "error" if finding.severity == "error" else "warning",
                "message": {"text": finding.message},
                "locations": [location],
            }
        )

    sarif = {
        "$schema": "https://json.schemastore.org/sarif-2.1.0.json",
        "version": "2.1.0",
        "runs": [
            {
                "tool": {
                    "driver": {
                        "name": "envdrift",
                        "version": __version__,
                        "informationUri": "https://github.com/nishchay27/envdrift",
                        "rules": list(seen_rules.values()),
                    }
                },
                "results": results,
            }
        ],
    }
    return json.dumps(sarif, indent=2)


def format_diff_table(report: AnalysisReport, env_exists: bool) -> str:
    """Format a presence matrix comparing .env.example, .env, and code references."""
    example_set = set(report.example_keys)
    env_set = set(report.env_keys)
    all_keys = sorted(example_set | env_set | set(report.code_references.keys()))

    if not all_keys:
        return "No environment variables found across .env.example, .env, or code."

    key_width = max(len("KEY"), max(len(k) for k in all_keys))
    header = f"{'KEY':<{key_width}}  EXAMPLE  ENV      CODE"
    sep = f"{'-' * key_width}  -------  -------  ----"
    rows = [header, sep]

    for key in all_keys:
        in_example = "yes" if key in example_set else "no"
        in_env = ("yes" if key in env_set else "no") if env_exists else "n/a"
        ref_count = len(report.code_references.get(key, []))
        in_code = str(ref_count) if ref_count else "0"
        rows.append(f"{key:<{key_width}}  {in_example:<7}  {in_env:<7}  {in_code}")

    return "\n".join(rows)
