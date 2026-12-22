"""`pykja config` command."""

from contextlib import contextmanager
import os
import sys

import typer
from rich.console import Console
from rich.markup import escape

from ..configfile import ConfigError, get_setting, write_settings
from ._shared import _die, _run

# soft_wrap keeps long URLs and paths on one line, so they can be copied.
_stdout = Console(soft_wrap=True)
from .status import _load_status

_stderr = Console(stderr=True)

_URL = "VIKUNJA_URL"
_TOKEN = "VIKUNJA_TOKEN"


def normalize_url(raw: str) -> str:
    """Turn what people type into the API root, e.g. vikunja.example.com/api/v1."""
    url = raw.strip()
    if "://" not in url:
        url = f"https://{url}"
    url = url.rstrip("/")
    if not url.endswith("/api/v1"):
        url = f"{url}/api/v1"
    return url


@contextmanager
def _environment(values: dict[str, str]):
    """Set environment variables for the duration of the block."""
    saved = {key: os.environ.get(key) for key in values}
    os.environ.update(values)
    try:
        yield
    finally:
        for key, value in saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


def _hide_token_input() -> bool:
    # Hidden prompts read from the terminal, so piped input would be ignored.
    return sys.stdin.isatty()


def _prompt_token(current: str | None) -> str:
    hide = _hide_token_input()
    if current:
        token = typer.prompt(
            "API token (Enter keeps the current one)",
            default="",
            show_default=False,
            hide_input=hide,
        )
        return token.strip() or current
    while True:
        token = typer.prompt("API token", hide_input=hide).strip()
        if token:
            return token


def config():
    """Set up the Vikunja URL and API token interactively."""
    shell_values = {key: os.environ.get(key) or None for key in (_URL, _TOKEN)}

    url = normalize_url(typer.prompt("Vikunja URL", default=get_setting(_URL) or None))
    token = _prompt_token(get_setting(_TOKEN))

    with _environment({_URL: url, _TOKEN: token}):
        result = _run(_load_status())

    try:
        path = write_settings({_URL: url, _TOKEN: token})
    except ConfigError as err:
        _die(str(err))
    _stdout.print(f"[green]✓[/green] Saved to {escape(str(path))}")
    _stdout.print(
        f"Connected to {escape(url)} as [bold]{escape(result['username'])}[/bold] "
        f"(Vikunja {escape(result['version'])})"
    )

    saved = {_URL: url, _TOKEN: token}
    for key, value in shell_values.items():
        if value is not None and value != saved[key]:
            _stderr.print(
                f"[yellow]Warning:[/] {key} is also set in your environment and "
                "overrides the config file. Unset it or remove it from your shell profile.",
                soft_wrap=True,
            )
