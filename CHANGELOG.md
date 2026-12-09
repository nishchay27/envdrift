# Changelog

All notable changes to `envdrift` are documented in this file.

## [0.2.0] - 2026-12-09

### Added
- Configuration support via `.envdrift.toml` or `[tool.envdrift]` in `pyproject.toml`.
- `envdrift init` command to scaffold a starter `.envdrift.toml`.
- `envdrift sync --annotate` to include source reference comments for newly added keys.
- SARIF 2.1.0 output via `--format sarif`.
- Duplicate key detection (`duplicate_key`) in `.env` and `.env.example`.
- Inline suppression comments (`# envdrift: ignore` / `// envdrift: ignore`).
- Expanded static scanning for Python (`setdefault`, `in os.environ`), JS/TS (`Deno.env.get`, `Bun.env`), Go (`os.Getenv`, `os.LookupEnv`), and Rust (`env::var`, `env::var_os`, `env!`, `option_env!`).
- Reusable GitHub Action (`action.yml`) and pre-commit hook definition (`.pre-commit-hooks.yaml`).
- PEP 561 `py.typed` marker and strict `mypy` + `ruff` checks in CI.

## [0.1.0] - 2026-12-09

### Added
- Initial release with `check`, `scan`, and `sync` commands, `.env` parser, Python/JS/TS scanner, secret-in-example detection, and MIT license.
