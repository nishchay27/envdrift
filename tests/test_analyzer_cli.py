"""Tests for envdrift.analyzer and envdrift.cli."""

import json
from pathlib import Path

from envdrift.analyzer import analyze_project
from envdrift.cli import main


def test_analyze_clean_project(tmp_path: Path) -> None:
    (tmp_path / ".env.example").write_text("DATABASE_URL=\n# @optional\nDEBUG=\n", encoding="utf-8")
    (tmp_path / ".env").write_text("DATABASE_URL=postgres://localhost/db\n", encoding="utf-8")
    (tmp_path / "app.py").write_text(
        'import os\nDB = os.environ["DATABASE_URL"]\nDBG = os.getenv("DEBUG")\n',
        encoding="utf-8",
    )

    report = analyze_project(tmp_path)
    # DEBUG is @optional so missing from .env is only a warning, 0 errors
    assert report.error_count == 0
    assert report.warning_count == 1
    assert report.findings[0].code == "missing_from_env"
    assert report.has_failures(strict=False) is False
    assert report.has_failures(strict=True) is True


def test_analyze_detects_drift_and_secret_leak(tmp_path: Path) -> None:
    fake_gh_token = "ghp_" + "a1b2c3d4e5" * 3
    (tmp_path / ".env.example").write_text(
        f"GH_TOKEN={fake_gh_token}\nOLD_FLAG=true\n",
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


def test_cli_check_json_and_sync(tmp_path: Path, capsys: object) -> None:
    (tmp_path / ".env.example").write_text("PORT=3000\n", encoding="utf-8")
    (tmp_path / "server.ts").write_text(
        "const port = process.env.PORT;\nconst jwt = process.env.JWT_SECRET;\n",
        encoding="utf-8",
    )

    exit_code = main(["check", str(tmp_path), "--format", "json"])
    assert exit_code == 1
    captured = capsys.readouterr()  # type: ignore[attr-defined]
    data = json.loads(captured.out)
    assert data["errors"] == 1
    assert data["findings"][0]["key"] == "JWT_SECRET"

    sync_exit = main(["sync", str(tmp_path)])
    assert sync_exit == 0
    assert "JWT_SECRET=" in (tmp_path / ".env.example").read_text(encoding="utf-8")

    recheck_exit = main(["check", str(tmp_path)])
    assert recheck_exit == 0
