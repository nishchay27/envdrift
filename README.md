# envdrift

Zero-dependency Python CLI and library that detects drift between `.env`, `.env.example`, and environment variable references in your codebase.

## Why envdrift?

- Catches environment variables referenced in code (`os.getenv`, `os.environ`, `process.env`, `import.meta.env`) that were never documented in `.env.example`.
- Catches missing or empty required keys in `.env` compared to `.env.example`.
- Flags unused keys left behind in `.env.example`.
- Detects real-looking credentials accidentally committed to `.env.example`.
- Emits human-readable text, JSON, or GitHub Actions annotations (`--format github`).

## Installation

Requires Python 3.11+.

```bash
pip install -e .
```

Or run directly from source without installing runtime dependencies:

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
- `--format {text,json,github}`: Output format.

### Optional vs. required keys

Mark optional keys in `.env.example` with a `# @optional` comment on the preceding line:

```dotenv
DATABASE_URL=postgres://localhost:5432/app

# @optional
SENTRY_DSN=
```

### Scan code references

```bash
envdrift scan .
envdrift scan . --format json
```

### Sync missing keys to `.env.example`

```bash
envdrift sync . --dry-run
envdrift sync .
```

## Development

```bash
python3 -m pip install -e ".[dev]"
pytest -v
```

## License

MIT — see [LICENSE](./LICENSE).
