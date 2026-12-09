# Contributing to envdrift

Thank you for your interest in contributing!

## Local Setup

```bash
git clone https://github.com/nishchay27/envdrift.git
cd envdrift
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install -e ".[dev]"
```

## Running Tests

```bash
pytest -v
```

## Pull Request Guidelines

- Keep changes focused and add unit tests for any new behavior or bug fix.
- Avoid adding third-party runtime dependencies; `envdrift` intentionally relies only on the Python standard library.
- Verify `pytest -v` passes before opening a pull request.
