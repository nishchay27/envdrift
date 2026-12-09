"""Tests for schema validation, Docker/Compose scanning, diff, and markdown."""

import json
from pathlib import Path

import pytest

from envdrift.analyzer import analyze_project
from envdrift.cli import main
from envdrift.scanner import scan_compose_source, scan_dockerfile_source
from envdrift.schema import validate_value_type


def test_schema_type_validators() -> None:
    assert validate_value_type("8080", "port") is None
    assert validate_value_type("70000", "port") is not None
    assert validate_value_type("42", "int") is None
    assert validate_value_type("abc", "int") is not None
    assert validate_value_type("3.14", "float") is None
    assert validate_value_type("true", "bool") is None
    assert validate_value_type("maybe", "bool") is not None
    assert validate_value_type("https://example.com", "url") is None
    assert validate_value_type("not-a-url", "url") is not None
    assert validate_value_type("prod", "enum(dev,staging,prod)") is None
    assert validate_value_type("qa", "enum(dev,staging,prod)") is not None


def test_compose_and_dockerfile_scanning() -> None:
    compose = """
services:
  api:
    image: app:latest
    ports:
      - "${API_PORT:-8000}:8000"
    environment:
      - DATABASE_URL
      - LOG_LEVEL=info
      - EXTRA_SECRET=${API_SECRET:?missing}
      - ESCAPED=$$LITERAL
"""
    dockerfile = """
FROM python:3.12-slim
ARG TARGETPLATFORM
ARG APP_VERSION=1.0
ARG NPM_TOKEN
"""
    compose_refs = scan_compose_source(compose, Path("docker-compose.yml"))
    assert [r.key for r in compose_refs] == ["API_PORT", "DATABASE_URL", "API_SECRET"]

    docker_refs = scan_dockerfile_source(dockerfile, Path("Dockerfile"))
    assert [r.key for r in docker_refs] == ["NPM_TOKEN"]


def test_analyzer_schema_and_extra_in_env(tmp_path: Path) -> None:
    (tmp_path / ".env.example").write_text(
        "# @type=port\nPORT=8000\n# @type=enum(dev,prod)\nAPP_ENV=dev\n",
        encoding="utf-8",
    )
    (tmp_path / ".env").write_text(
        "PORT=notaport\nAPP_ENV=staging\nUNTRACKED=1\n",
        encoding="utf-8",
    )
    (tmp_path / "app.py").write_text(
        'import os\nos.getenv("PORT")\nos.getenv("APP_ENV")\n',
        encoding="utf-8",
    )

    report = analyze_project(tmp_path)
    codes = [(f.code, f.key) for f in report.findings]
    assert ("invalid_value_type", "PORT") in codes
    assert ("invalid_value_type", "APP_ENV") in codes
    assert ("extra_in_env", "UNTRACKED") in codes


def test_cli_diff_and_markdown_output(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    (tmp_path / ".env.example").write_text("PORT=3000\nOLD_VAR=1\n", encoding="utf-8")
    (tmp_path / ".env").write_text("PORT=3000\nEXTRA_VAR=2\n", encoding="utf-8")
    (tmp_path / "docker-compose.yml").write_text(
        "services:\n  web:\n    ports:\n      - '${PORT}:3000'\n",
        encoding="utf-8",
    )

    assert main(["diff", str(tmp_path), "--format", "json"]) == 0
    rows = json.loads(capsys.readouterr().out)
    by_key = {row["key"]: row for row in rows}
    assert by_key["PORT"] == {
        "key": "PORT",
        "in_example": True,
        "in_env": True,
        "code_references": 1,
    }
    assert by_key["EXTRA_VAR"]["in_example"] is False
    assert by_key["EXTRA_VAR"]["in_env"] is True

    assert main(["check", str(tmp_path), "--format", "markdown"]) == 1
    md = capsys.readouterr().out
    assert "| Severity | Rule | Key | Location | Details |" in md
    assert "`missing_from_env`" in md
    assert "`extra_in_env`" in md
    assert "`unused_in_code`" in md
