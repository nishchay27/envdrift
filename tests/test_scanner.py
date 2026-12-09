"""Tests for envdrift.scanner."""

from pathlib import Path

from envdrift.scanner import scan_directory, scan_js_source, scan_python_source


def test_scan_python_ast_variants() -> None:
    src = """
import os
import os as operating_sys
from os import environ, getenv as get_env

a = os.getenv("FIRST_VAR")
b = os.getenv(key="SECOND_VAR", default="x")
c = os.environ["THIRD_VAR"]
d = os.environ.get("FOURTH_VAR")
e = environ["FIFTH_VAR"]
f = get_env("SIXTH_VAR")
g = operating_sys.environ.pop("SEVENTH_VAR", None)
# Ignore dynamic keys
h = os.getenv(dynamic_name)
"""
    refs = scan_python_source(src, Path("app.py"))
    assert [r.key for r in refs] == [
        "FIRST_VAR",
        "SECOND_VAR",
        "THIRD_VAR",
        "FOURTH_VAR",
        "FIFTH_VAR",
        "SIXTH_VAR",
        "SEVENTH_VAR",
    ]


def test_scan_js_and_ts_patterns() -> None:
    src = """
const url = process.env.API_URL;
const token = process.env["AUTH_TOKEN"];
const viteKey = import.meta.env.VITE_PUBLIC_KEY;
"""
    refs = scan_js_source(src, Path("config.ts"))
    assert [r.key for r in refs] == ["API_URL", "AUTH_TOKEN", "VITE_PUBLIC_KEY"]


def test_scan_directory_ignores_venv_and_node_modules(tmp_path: Path) -> None:
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "main.py").write_text('import os\nos.getenv("APP_SECRET")\n', encoding="utf-8")

    (tmp_path / "node_modules" / "pkg").mkdir(parents=True)
    (tmp_path / "node_modules" / "pkg" / "index.js").write_text(
        "const x = process.env.SHOULD_IGNORE;\n",
        encoding="utf-8",
    )

    refs = scan_directory(tmp_path)
    assert [(r.key, str(r.path)) for r in refs] == [("APP_SECRET", "src/main.py")]
