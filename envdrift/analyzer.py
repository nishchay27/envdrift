"""Drift and secret-leak analysis across .env, .env.example, and code."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from .dotenv import DuplicateKey, EnvEntry, parse_env_file_detailed
from .scanner import EnvReference, scan_directory
from .schema import validate_value_type

_SECRET_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("GitHub token", re.compile(r"^(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,})$")),
    ("GitLab token", re.compile(r"^glpat-[A-Za-z0-9_-]{20,}$")),
    ("AWS access key", re.compile(r"^AKIA[0-9A-Z]{16}$")),
    ("Anthropic API key", re.compile(r"^sk-ant-[A-Za-z0-9_-]{16,}$")),
    ("OpenAI/Stripe-style secret key", re.compile(r"^(?:sk|rk)_(?:live|test)_[A-Za-z0-9]{16,}$")),
    ("Generic sk- token", re.compile(r"^sk-[A-Za-z0-9]{24,}$")),
    ("Slack token", re.compile(r"^xox[baprs]-[A-Za-z0-9-]{12,}$")),
    ("SendGrid API key", re.compile(r"^SG\.[A-Za-z0-9_-]{16,}\.[A-Za-z0-9_-]{16,}$")),
    ("Google API key", re.compile(r"^AIza[0-9A-Za-z_-]{35}$")),
    ("npm token", re.compile(r"^npm_[A-Za-z0-9]{30,}$")),
    ("Private key block", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----")),
)

_BUILT_IN_IGNORED_VARS = frozenset({"NODE_ENV", "PATH", "HOME", "PWD", "CI"})


@dataclass(frozen=True)
class Finding:
    """Represents a single drift or hygiene finding."""

    severity: str  # "error" | "warning"
    code: str
    key: str
    message: str
    path: str | None = None
    line: int | None = None

    def to_dict(self) -> dict[str, object]:
        return {
            "severity": self.severity,
            "code": self.code,
            "key": self.key,
            "message": self.message,
            "path": self.path,
            "line": self.line,
        }


@dataclass(frozen=True)
class AnalysisReport:
    """Aggregated findings and discovered environment inventory."""

    findings: list[Finding]
    example_keys: list[str]
    env_keys: list[str]
    code_references: dict[str, list[EnvReference]]

    @property
    def error_count(self) -> int:
        return sum(1 for f in self.findings if f.severity == "error")

    @property
    def warning_count(self) -> int:
        return sum(1 for f in self.findings if f.severity == "warning")

    def has_failures(self, strict: bool = False) -> bool:
        if self.error_count > 0:
            return True
        return strict and self.warning_count > 0


def detect_secret_label(value: str) -> str | None:
    """Return a matching secret type label if value looks like a real credential."""
    if not value:
        return None
    for label, pattern in _SECRET_PATTERNS:
        if pattern.search(value):
            return label
    return None


def _rel_display(path: Path, root: Path) -> str:
    return str(path.relative_to(root)) if path.is_relative_to(root) else str(path)


def _duplicate_findings(
    duplicates: list[DuplicateKey],
    file_label: str,
    ignored: frozenset[str],
) -> list[Finding]:
    items: list[Finding] = []
    for dup in duplicates:
        if dup.key in ignored:
            continue
        items.append(
            Finding(
                severity="warning",
                code="duplicate_key",
                key=dup.key,
                message=(
                    f"{dup.key} is defined multiple times in {file_label} "
                    f"(first at line {dup.first_line})."
                ),
                path=file_label,
                line=dup.duplicate_line,
            )
        )
    return items


def analyze_project(
    root: Path,
    env_path: Path | None = None,
    example_path: Path | None = None,
    ignore_keys: frozenset[str] = frozenset(),
    ignore_paths: tuple[str, ...] = (),
    check_unused: bool = True,
) -> AnalysisReport:
    """Analyze drift between .env, .env.example, and code references under root."""
    resolved_env = env_path or (root / ".env")
    resolved_example = example_path or (root / ".env.example")

    example_parsed = (
        parse_env_file_detailed(resolved_example) if resolved_example.exists() else None
    )
    example_entries: dict[str, EnvEntry] = example_parsed.entries if example_parsed else {}

    env_exists = resolved_env.exists()
    env_parsed = parse_env_file_detailed(resolved_env) if env_exists else None
    env_entries: dict[str, EnvEntry] = env_parsed.entries if env_parsed else {}

    inline_ignored_example = frozenset(
        key for key, entry in example_entries.items() if entry.ignored
    )
    inline_ignored_env = frozenset(
        key for key, entry in env_entries.items() if entry.ignored
    )
    ignored = _BUILT_IN_IGNORED_VARS | ignore_keys | inline_ignored_example | inline_ignored_env

    refs = scan_directory(root, ignore_paths=ignore_paths)
    refs_by_key: dict[str, list[EnvReference]] = {}
    for ref in refs:
        if ref.key in ignored:
            continue
        refs_by_key.setdefault(ref.key, []).append(ref)

    findings: list[Finding] = []
    example_rel = _rel_display(resolved_example, root)
    env_rel = _rel_display(resolved_env, root)

    if example_parsed:
        findings.extend(_duplicate_findings(example_parsed.duplicates, example_rel, ignored))
    if env_parsed:
        findings.extend(_duplicate_findings(env_parsed.duplicates, env_rel, ignored))

    # 1. Check for real-looking secrets inside .env.example
    for key, entry in example_entries.items():
        if key in ignored:
            continue
        secret_label = detect_secret_label(entry.value)
        if secret_label:
            findings.append(
                Finding(
                    severity="error",
                    code="suspected_secret_in_example",
                    key=key,
                    message=(
                        f"{key} in {example_rel} looks like a real {secret_label}; "
                        "replace with a placeholder."
                    ),
                    path=example_rel,
                    line=entry.line,
                )
            )

    # 2. Check .env against .env.example (only when .env exists)
    if env_exists:
        for key, entry in example_entries.items():
            if key in ignored:
                continue
            if key not in env_entries:
                severity = "error" if entry.required else "warning"
                findings.append(
                    Finding(
                        severity=severity,
                        code="missing_from_env",
                        key=key,
                        message=f"{key} is declared in {example_rel} but missing from {env_rel}.",
                        path=example_rel,
                        line=entry.line,
                    )
                )
                continue

            env_entry = env_entries[key]
            if env_entry.value == "":
                if entry.required:
                    findings.append(
                        Finding(
                            severity="warning",
                            code="empty_in_env",
                            key=key,
                            message=f"{key} is required in {example_rel} but empty in {env_rel}.",
                            path=env_rel,
                            line=env_entry.line,
                        )
                    )
            elif entry.value_type:
                type_error = validate_value_type(env_entry.value, entry.value_type)
                if type_error:
                    findings.append(
                        Finding(
                            severity="error",
                            code="invalid_value_type",
                            key=key,
                            message=(
                                f"{key} in {env_rel} failed "
                                f"@type={entry.value_type}: {type_error}."
                            ),
                            path=env_rel,
                            line=env_entry.line,
                        )
                    )

        for key, env_entry in env_entries.items():
            if key in ignored:
                continue
            if key not in example_entries:
                findings.append(
                    Finding(
                        severity="warning",
                        code="extra_in_env",
                        key=key,
                        message=f"{key} is defined in {env_rel} but missing from {example_rel}.",
                        path=env_rel,
                        line=env_entry.line,
                    )
                )

    # 3. Check code references missing from .env.example
    for key, key_refs in sorted(refs_by_key.items()):
        if key not in example_entries:
            first = key_refs[0]
            findings.append(
                Finding(
                    severity="error",
                    code="undocumented_in_example",
                    key=key,
                    message=(
                        f"{key} is referenced in {first.path}:{first.line} "
                        f"but undocumented in {example_rel}."
                    ),
                    path=str(first.path),
                    line=first.line,
                )
            )

    # 4. Check keys in .env.example that are never referenced in scanned code
    if check_unused:
        for key, entry in example_entries.items():
            if key in ignored:
                continue
            if key not in refs_by_key:
                findings.append(
                    Finding(
                        severity="warning",
                        code="unused_in_code",
                        key=key,
                        message=(
                            f"{key} is listed in {example_rel} "
                            "but not referenced in scanned code."
                        ),
                        path=example_rel,
                        line=entry.line,
                    )
                )

    return AnalysisReport(
        findings=findings,
        example_keys=sorted(example_entries.keys()),
        env_keys=sorted(env_entries.keys()),
        code_references=refs_by_key,
    )
