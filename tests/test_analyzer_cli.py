"""Tests for envdrift.analyzer, config, formatters, and CLI."""

import json
from pathlib import Path

import pytest

from envdrift.analyzer import analyze_project
from envdrift.cli import main


def test_analyze_clean_project(tmp_path: Path) -> None:
    (tmp_path / ".env.example").write_text(
        "DATABASE_URL=\n# @optional\nDEBUG=\n",
        encoding="utf-8",
    )
    (tmp_path / ".env").write_text("DATABASE_URL=postgres://localhost/db\n", encoding="utf-8")
    (tmp_path / "app.py").write_text(
        'import os\nDB = os.environ["DATABASE_URL"]\nDBG = os.getenv("DEBUG")\n',
        encoding="utf-8",
    )

    report = analyze_project(tmp_path)
    assert report.error_count == 0
    assert report.warning_count == 1
    assert report.findings[0].code == "missing_from_env"
    assert report.has_failures(strict=False) is False
    assert report.has_failures(strict=True) is True


def test_analyze_detects_drift_duplicates_and_secret_leak(tmp_path: Path) -> None:
    fake_gh_token = "ghp_" + "a1b2c3d4e5" * 3
    (tmp_path / ".env.example").write_text(
        f"GH_TOKEN={fake_gh_token}\nOLD_FLAG=true\nOLD_FLAG=false\n",
        encoding="utf-8",
    )
    (tmp_path / ".env").write_text("OLD_FLAG=\n", encoding="utf-8")
    (tmp_path / "app.py").write_text(
        'import os\nos.getenv("GH_TOKEN")\nos.getenv("STRIPE_KEY")\n',
        encoding="utf-8",
    )

    report = analyze_project(tmp_path)
    codes = {f.code for f in report.findings}
    assert "suspected_secret_in_example" in codes
    assert "missing_from_env" in codes
    assert "empty_in_env" in codes
    assert "undocumented_in_example" in codes
    assert "unused_in_code" in codes
    assert "duplicate_key" in codes


def test_cli_check_sarif_and_sync_annotate(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    (tmp_path / ".env.example").write_text("PORT=3000\n", encoding="utf-8")
    (tmp_path / "server.ts").write_text(
        "const port = process.env.PORT;\nconst jwt = process.env.JWT_SECRET;\n",
        encoding="utf-8",
    )

    sarif_exit = main(["check", str(tmp_path), "--format", "sarif"])
    assert sarif_exit == 1
    sarif = json.loads(capsys.readouterr().out)
    assert sarif["version"] == "2.1.0"
    assert sarif["runs"][0]["results"][0]["ruleId"] == "undocumented_in_example"

    sync_exit = main(["sync", str(tmp_path), "--annotate"])
    assert sync_exit == 0
    capsys.readouterr()
    example_text = (tmp_path / ".env.example").read_text(encoding="utf-8")
    assert "# referenced in server.ts:2\nJWT_SECRET=\n" in example_text

    recheck_exit = main(["check", str(tmp_path)])
    assert recheck_exit == 0


def test_cli_init_and_toml_config(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert main(["init", str(tmp_path)]) == 0
    capsys.readouterr()
    assert (tmp_path / ".envdrift.toml").is_file()

    (tmp_path / ".envdrift.toml").write_text(
        'ignore = ["IGNORED_BY_CFG"]\nignore_paths = ["tests/*"]\nstrict = true\n',
        encoding="utf-8",
    )
    (tmp_path / ".env.example").write_text("APP_PORT=8080\n", encoding="utf-8")
    (tmp_path / "app.py").write_text(
        'import os\nos.getenv("APP_PORT")\nos.getenv("IGNORED_BY_CFG")\n',
        encoding="utf-8",
    )
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_dummy.py").write_text(
        'import os\nos.getenv("TEST_ONLY_VAR")\n',
        encoding="utf-8",
    )

    assert main(["check", str(tmp_path)]) == 0
    assert "OK: no drift detected" in capsys.readouterr().out
