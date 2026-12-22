"""The pykja config file: `$XDG_CONFIG_HOME/pykja/env`, one `KEY=VALUE` per line.

Environment variables override values from the file. This module must not
import the logger, because the logger reads its settings through it.
"""

import os
from pathlib import Path
import re
import sys
import tempfile

ENVIRONMENT = "environment"

# Paths already reported as unreadable, so each command warns once.
_warned: set[Path] = set()


class ConfigError(RuntimeError):
    """Raised when required runtime configuration is missing or unusable."""


def _reason(err: Exception) -> str:
    if isinstance(err, UnicodeDecodeError):
        return "not valid UTF-8"
    return getattr(err, "strerror", None) or str(err)


def _environment_value(name: str) -> str | None:
    # An empty variable (e.g. from docker compose ${VAR} passthrough) counts as unset.
    return os.environ.get(name) or None


def config_path() -> Path:
    base = os.getenv("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / "pykja" / "env"


def _parse_line(line: str) -> tuple[str, str] | None:
    line = line.strip()
    if not line or line.startswith("#"):
        return None
    line = re.sub(r"^export\s+", "", line)
    key, sep, value = line.partition("=")
    key = key.strip()
    if not sep or not key or not key.replace("_", "").isalnum():
        return None
    return key, _parse_value(value.strip())


def _parse_value(value: str) -> str:
    # Like a shell: a quoted value ends at its closing quote, and in an unquoted
    # value a # after whitespace starts a comment.
    if value[:1] in ("'", '"'):
        end = value.find(value[0], 1)
        if end != -1:
            return value[1:end]
    return re.split(r"\s+#", value, maxsplit=1)[0].strip()


def read_config(path: Path | None = None) -> dict[str, str]:
    path = path or config_path()
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return {}
    except (OSError, UnicodeDecodeError) as err:
        if path not in _warned:
            _warned.add(path)
            sys.stderr.write(f"Warning: ignoring {path}: {_reason(err)}\n")
        return {}
    settings: dict[str, str] = {}
    for line in text.splitlines():
        parsed = _parse_line(line)
        if parsed:
            # Last one wins, as when a shell sources the file.
            settings[parsed[0]] = parsed[1]
    return settings


def get_setting(name: str) -> str | None:
    return _environment_value(name) or read_config().get(name)


def setting_source(name: str) -> str | None:
    if _environment_value(name):
        return ENVIRONMENT
    if name in read_config():
        return str(config_path())
    return None


def write_settings(updates: dict[str, str], path: Path | None = None) -> Path:
    """Set keys in the config file, keeping every other line as it is."""
    path = path or config_path()
    # Write through a symlink (e.g. dotfiles managed by stow) instead of replacing it.
    target = path.resolve() if path.is_symlink() else path
    try:
        lines = target.read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        lines = []
    except (OSError, UnicodeDecodeError) as err:
        raise ConfigError(f"Could not read {target}: {_reason(err)}") from None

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

    try:
        target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        target.parent.chmod(0o700)
        fd, tmp = tempfile.mkstemp(dir=target.parent, prefix=".env.")
    except OSError as err:
        raise ConfigError(f"Could not write {target}: {_reason(err)}") from None
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write("\n".join(out) + "\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(tmp, 0o600)
        os.replace(tmp, target)
    except BaseException as err:
        Path(tmp).unlink(missing_ok=True)
        if isinstance(err, OSError):
            raise ConfigError(f"Could not write {target}: {_reason(err)}") from None
        raise
    return path
