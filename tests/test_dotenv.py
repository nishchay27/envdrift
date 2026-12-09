"""Tests for envdrift.dotenv."""

from pathlib import Path

from envdrift.dotenv import (
    append_missing_keys,
    parse_env_text,
    parse_env_text_detailed,
)


def test_parse_basic_and_export_and_quotes() -> None:
    content = """
    # Database configuration
    DATABASE_URL=postgres://localhost/app
    export API_KEY="my-secret" # inline comment
    SINGLE='hello # not a comment'
    ESCAPED="line1\\nline2"
    EMPTY=
    """
    entries = parse_env_text(content)
    assert entries["DATABASE_URL"].value == "postgres://localhost/app"
    assert entries["API_KEY"].value == "my-secret"
    assert entries["SINGLE"].value == "hello # not a comment"
    assert entries["ESCAPED"].value == "line1\nline2"
    assert entries["EMPTY"].value == ""


def test_parse_optional_and_ignore_annotations() -> None:
    content = """
    # @optional
    SENTRY_DSN=
    # @required
    REDIS_URL=redis://localhost:6379
    LEGACY_KEY=abc # envdrift: ignore
    """
    entries = parse_env_text(content)
    assert entries["SENTRY_DSN"].required is False
    assert entries["REDIS_URL"].required is True
    assert entries["LEGACY_KEY"].ignored is True


def test_parse_detects_duplicate_keys() -> None:
    content = """
    PORT=3000
    HOST=localhost
    PORT=8080
    """
    parsed = parse_env_text_detailed(content)
    assert parsed.entries["PORT"].value == "8080"
    assert len(parsed.duplicates) == 1
    assert parsed.duplicates[0].key == "PORT"
    assert parsed.duplicates[0].first_line == 2
    assert parsed.duplicates[0].duplicate_line == 4


def test_append_missing_keys_with_annotations(tmp_path: Path) -> None:
    env_example = tmp_path / ".env.example"
    env_example.write_text("PORT=8000", encoding="utf-8")

    added = append_missing_keys(
        env_example,
        ["PORT", "DATABASE_URL", "JWT_SECRET"],
        annotations={"DATABASE_URL": ["app.py:4"]},
    )
    assert added == 2
    assert env_example.read_text(encoding="utf-8") == (
        "PORT=8000\n# referenced in app.py:4\nDATABASE_URL=\nJWT_SECRET=\n"
    )
