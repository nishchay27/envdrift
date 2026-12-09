"""Tests for envdrift.scanner."""

from pathlib import Path

from envdrift.scanner import (
    scan_directory,
    scan_go_source,
    scan_js_source,
    scan_python_source,
    scan_rust_source,
)


def test_scan_python_ast_variants_and_suppression() -> None:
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
h = os.environ.setdefault("EIGHTH_VAR", "1")
has_key = "NINTH_VAR" in os.environ
suppressed = os.getenv("IGNORED_VAR")  # envdrift: ignore
# Ignore dynamic keys
dyn = os.getenv(dynamic_name)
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
        "EIGHTH_VAR",
        "NINTH_VAR",
    ]


def test_scan_js_go_and_rust_patterns() -> None:
    js_src = """
const url = process.env.API_URL;
const token = process.env["AUTH_TOKEN"];
const viteKey = import.meta.env.VITE_PUBLIC_KEY;
const denoKey = Deno.env.get("DENO_SECRET");
const bunKey = Bun.env.BUN_PORT;
const ignored = process.env.SKIP_ME; // envdrift: ignore=SKIP_ME
"""
    go_src = """
package main
import "os"
func load() {
    _ = os.Getenv("GO_DSN")
    _, _ = os.LookupEnv("GO_REGION")
}
"""
    rs_src = """
fn load() {
    let _ = std::env::var("RUST_ADDR");
    let _ = env::var_os("RUST_OPT");
    let _ = option_env!("BUILD_SHA");
}
"""
    assert [r.key for r in scan_js_source(js_src, Path("config.ts"))] == [
        "API_URL",
        "AUTH_TOKEN",
        "VITE_PUBLIC_KEY",
        "DENO_SECRET",
        "BUN_PORT",
    ]
    assert [r.key for r in scan_go_source(go_src, Path("main.go"))] == [
        "GO_DSN",
        "GO_REGION",
    ]
    assert [r.key for r in scan_rust_source(rs_src, Path("main.rs"))] == [
        "RUST_ADDR",
        "RUST_OPT",
        "BUILD_SHA",
    ]


def test_scan_directory_ignores_dirs_and_custom_paths(tmp_path: Path) -> None:
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "main.py").write_text(
        'import os\nos.getenv("APP_SECRET")\n',
        encoding="utf-8",
    )

    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_app.py").write_text(
        'import os\nos.getenv("TEST_ONLY")\n',
        encoding="utf-8",
    )

    (tmp_path / "node_modules" / "pkg").mkdir(parents=True)
    (tmp_path / "node_modules" / "pkg" / "index.js").write_text(
        "const x = process.env.SHOULD_IGNORE;\n",
        encoding="utf-8",
    )

    refs = scan_directory(tmp_path, ignore_paths=("tests/*",))
    assert [(r.key, str(r.path)) for r in refs] == [("APP_SECRET", "src/main.py")]
