# envdrift

Zero-dependency Python CLI and library that detects drift between `.env`, `.env.example`, and environment variable references across your codebase.

## Features

- **Polyglot static scanning**:
  - **Python** (AST-based): `os.getenv`, `os.environ[...]`, `os.environ.get`, `os.environ.pop`, `os.environ.setdefault`, and `"KEY" in os.environ`
  - **JavaScript / TypeScript**: `process.env`, `import.meta.env`, `Deno.env.get`, and `Bun.env`
  - **Go**: `os.Getenv` and `os.LookupEnv`
  - **Rust**: `std::env::var`, `std::env::var_os`, `env!`, and `option_env!`
- **Drift & hygiene checks**:
  - `undocumented_in_example` — variables referenced in code but missing from `.env.example`
  - `missing_from_env` — keys declared in `.env.example` missing from `.env`
  - `empty_in_env` — required keys with empty values in `.env`
  - `unused_in_code` — stale keys in `.env.example` never referenced in scanned code
  - `duplicate_key` — keys declared multiple times in `.env` or `.env.example`
  - `suspected_secret_in_example` — real-looking credentials accidentally committed to `.env.example`
- **CI-ready outputs**: `text`, `json`, `github` workflow annotations, and `sarif` (2.1.0).
- **Project configuration**: `.envdrift.toml` or `[tool.envdrift]` in `pyproject.toml`.

## Installation

Requires Python 3.11+.

```bash
pip install -e .
```

Or run directly from source with zero third-party runtime dependencies:

```bash
python3 -m envdrift.cli --help
```

## Usage

### Check for drift

```bash
envdrift check .
```

Supported flags:

- `--env PATH`: Path to `.env` (defaults to `<path>/.env`).
- `--example PATH`: Path to `.env.example` (defaults to `<path>/.env.example`).
- `--ignore KEY1,KEY2`: Comma-separated list of variable names to ignore.
- `--no-unused`: Skip `unused_in_code` warnings.
- `--strict`: Exit with code `1` on warnings as well as errors.
- `--format {text,json,github,sarif}`: Output format.

### Configuration file

Scaffold `.envdrift.toml` with:

```bash
envdrift init
```

Or configure `[tool.envdrift]` in `pyproject.toml`:

```toml
[tool.envdrift]
ignore = ["LOG_LEVEL"]
ignore_paths = ["tests/*", "scripts/seed.py"]
strict = false
check_unused = true
```

### Optional keys & inline suppressions

Mark optional keys in `.env.example` with `# @optional`, or suppress specific lines in code or `.env.example`:

```dotenv
DATABASE_URL=postgres://localhost:5432/app

# @optional
SENTRY_DSN=
```

```python
DEBUG_OVERRIDE = os.getenv("LOCAL_DEBUG_HOOK")  # envdrift: ignore
```

### Scan & sync

```bash
envdrift scan .
envdrift sync . --dry-run
envdrift sync . --annotate
```

## GitHub Actions & pre-commit

Use `envdrift` directly in GitHub Actions:

```yaml
- uses: actions/checkout@v4
- uses: nishchay27/envdrift@main
  with:
    format: github
    strict: "true"
```

Or add it to `.pre-commit-config.yaml`:

```yaml
- repo: https://github.com/nishchay27/envdrift
  rev: main
  hooks:
    - id: envdrift
```

## Development

```bash
python3 -m pip install -e ".[dev]"
pytest -v
ruff check .
mypy envdrift tests
```

## License

MIT — see [LICENSE](./LICENSE).
