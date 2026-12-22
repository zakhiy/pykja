"""Output, error handling, and event-loop helpers shared by all commands."""

import asyncio
import builtins
import json
from typing import Annotated

import httpx
import typer
from typer.core import TyperGroup
from rich import print
from rich.console import Console
from rich.markup import escape

from ..api import VikunjaResponseError
from ..config import ConfigError

_stderr = Console(stderr=True)

MutationFormattedOption = Annotated[
    bool,
    typer.Option("--formatted", "-f", help="Output human-readable status"),
]


class RootGroup(TyperGroup):
    """Lists command groups before single commands and hides the completion flags.

    `--install-completion` and `--show-completion` still work; they are only left
    out of `--help`, which Typer offers no setting for.
    """

    _HIDDEN = {"install_completion", "show_completion"}

    # Typer 0.28 bundles its own copy of Click, so this module avoids importing
    # click and checks for Typer's classes instead.
    def get_params(self, ctx: typer.Context) -> list:
        params = super().get_params(ctx)
        for param in params:
            if param.name in self._HIDDEN:
                param.hidden = True
        return params

    def list_commands(self, ctx: typer.Context) -> list[str]:
        names = super().list_commands(ctx)
        groups = [n for n in names if isinstance(self.commands[n], TyperGroup)]
        return groups + [n for n in names if n not in groups]


def make_app(**kwargs) -> typer.Typer:
    """A Typer app with plain help and error output instead of Rich panels."""
    return typer.Typer(rich_markup_mode=None, **kwargs)


def _die(message: str) -> None:
    _stderr.print(f"[bold red]Error:[/] {escape(message)}", soft_wrap=True)
    raise typer.Exit(1)


def _http_error_message(exc: httpx.HTTPStatusError) -> str:
    """Vikunja errors look like {"code": 4002, "message": "..."}; show the message."""
    try:
        body = exc.response.json()
    except ValueError:
        body = None
    if isinstance(body, dict) and isinstance(body.get("message"), str):
        message = body["message"]
    else:
        text = exc.response.text.strip()
        message = text or f"HTTP {exc.response.status_code} from {exc.request.url}"
    if exc.response.status_code == 401:
        if not message.endswith((".", "!", "?")):
            message += "."
        message += " Check VIKUNJA_TOKEN: the token may have expired or been revoked."
    return message


def _emit_mutation_result(payload: dict, message: str, formatted: bool) -> None:
    if formatted:
        print(message)
    else:
        builtins.print(json.dumps(payload))


def _mutation_payload(mutation: str, **payload) -> dict:
    return {"ok": True, "mutation": mutation, **payload}


def _run(coro):
    try:
        return asyncio.run(coro)
    except (ConfigError, VikunjaResponseError) as exc:
        _die(str(exc))
    except httpx.HTTPStatusError as exc:
        _die(_http_error_message(exc))
    except httpx.HTTPError as exc:
        _die(f"Could not reach Vikunja: {exc}")
