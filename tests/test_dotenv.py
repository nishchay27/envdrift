"""Tests for envdrift.dotenv."""

from pathlib import Path

from envdrift.dotenv import append_missing_keys, parse_env_text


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


def test_parse_optional_annotation() -> None:
    content = """
    # @optional
    SENTRY_DSN=
    # @required
    REDIS_URL=redis://localhost:6379
    """
    entries = parse_env_text(content)
    assert entries["SENTRY_DSN"].required is False
    assert entries["REDIS_URL"].required is True


def test_append_missing_keys_preserves_existing(tmp_path: Path) -> None:
    env_example = tmp_path / ".env.example"
    env_example.write_text("PORT=8000", encoding="utf-8")

    added = append_missing_keys(env_example, ["PORT", "DATABASE_URL", "JWT_SECRET"])
    assert added == 2
    assert env_example.read_text(encoding="utf-8") == "PORT=8000\nDATABASE_URL=\nJWT_SECRET=\n"
