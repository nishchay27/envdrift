"""Tests for envdrift.config."""

from pathlib import Path

from envdrift.config import load_config


def test_load_config_from_pyproject(tmp_path: Path) -> None:
    (tmp_path / "pyproject.toml").write_text(
        """
[tool.envdrift]
env = ".env.local"
example = ".env.template"
ignore = ["PORT", "DEBUG"]
ignore_paths = ["scripts/*"]
strict = true
check_unused = false
""",
        encoding="utf-8",
    )

    cfg = load_config(tmp_path)
    assert cfg.env_file == ".env.local"
    assert cfg.example_file == ".env.template"
    assert cfg.ignore_keys == frozenset({"PORT", "DEBUG"})
    assert cfg.ignore_paths == ("scripts/*",)
    assert cfg.strict is True
    assert cfg.check_unused is False
