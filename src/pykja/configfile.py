"""The pykja config file: `$XDG_CONFIG_HOME/pykja/env`, one `KEY=VALUE` per line.

Environment variables override values from the file. This module must not
import the logger, because the logger reads its settings through it.
"""

import os
from pathlib import Path
import tempfile

ENVIRONMENT = "environment"


def config_path() -> Path:
    base = os.getenv("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / "pykja" / "env"


def _parse_line(line: str) -> tuple[str, str] | None:
    line = line.strip()
    if not line or line.startswith("#"):
        return None
    line = line.removeprefix("export ").lstrip()
    key, sep, value = line.partition("=")
    key = key.strip()
    if not sep or not key or not key.replace("_", "").isalnum():
        return None
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        value = value[1:-1]
    return key, value


def read_config(path: Path | None = None) -> dict[str, str]:
    path = path or config_path()
    try:
        text = path.read_text()
    except FileNotFoundError:
        return {}
    settings: dict[str, str] = {}
    for line in text.splitlines():
        parsed = _parse_line(line)
        if parsed:
            settings.setdefault(parsed[0], parsed[1])
    return settings


def get_setting(name: str) -> str | None:
    if name in os.environ:
        return os.environ[name]
    return read_config().get(name)


def setting_source(name: str) -> str | None:
    if name in os.environ:
        return ENVIRONMENT
    if name in read_config():
        return str(config_path())
    return None


def write_settings(updates: dict[str, str], path: Path | None = None) -> Path:
    """Set keys in the config file, keeping every other line as it is."""
    path = path or config_path()
    try:
        lines = path.read_text().splitlines()
    except FileNotFoundError:
        lines = []

    written: set[str] = set()
    out: list[str] = []
    for line in lines:
        parsed = _parse_line(line)
        key = parsed[0] if parsed else None
        if key in updates:
            if key not in written:
                out.append(f"{key}={updates[key]}")
                written.add(key)
            continue
        out.append(line)
    out.extend(f"{key}={value}" for key, value in updates.items() if key not in written)

    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".env.")
    try:
        with os.fdopen(fd, "w") as handle:
            handle.write("\n".join(out) + "\n")
        os.chmod(tmp, 0o600)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
    return path
