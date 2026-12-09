"""Lightweight schema type validation for .env values."""

from __future__ import annotations

import re
from urllib.parse import urlparse

_BOOL_VALUES = frozenset({"true", "false", "1", "0", "yes", "no", "on", "off"})
_ENUM_RE = re.compile(r"^enum\((.+)\)$", re.IGNORECASE)
_URL_SCHEMES = frozenset(
    {
        "http",
        "https",
        "postgres",
        "postgresql",
        "mysql",
        "redis",
        "rediss",
        "mongodb",
        "mongodb+srv",
        "amqp",
        "amqps",
        "ws",
        "wss",
        "sqlite",
    }
)


def validate_value_type(value: str, type_spec: str) -> str | None:
    """Validate an env value against a @type spec. Returns an error reason or None."""
    spec = type_spec.strip()
    lowered = spec.lower()

    if lowered == "int":
        try:
            int(value)
        except ValueError:
            return f"expected an integer, got {value!r}"
        return None

    if lowered == "float":
        try:
            float(value)
        except ValueError:
            return f"expected a float, got {value!r}"
        return None

    if lowered == "port":
        try:
            port = int(value)
        except ValueError:
            return f"expected a TCP/UDP port (1-65535), got {value!r}"
        if not 1 <= port <= 65535:
            return f"expected a port between 1 and 65535, got {port}"
        return None

    if lowered == "bool":
        if value.strip().lower() not in _BOOL_VALUES:
            return f"expected a boolean (true/false/1/0/yes/no), got {value!r}"
        return None

    if lowered == "url":
        parsed = urlparse(value.strip())
        if parsed.scheme.lower() not in _URL_SCHEMES or (
            parsed.scheme.lower() != "sqlite" and not parsed.netloc
        ):
            return f"expected a valid URL, got {value!r}"
        return None

    enum_match = _ENUM_RE.match(spec)
    if enum_match:
        choices = [item.strip() for item in enum_match.group(1).split(",") if item.strip()]
        if choices and value not in choices:
            allowed = ", ".join(choices)
            return f"expected one of [{allowed}], got {value!r}"
        return None

    return None
