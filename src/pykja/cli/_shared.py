"""Output, error handling, and event-loop helpers shared by all commands."""

import asyncio
import builtins
import json
from typing import Annotated

import httpx
import typer
from rich import print

from ..config import ConfigError

MutationFormattedOption = Annotated[
    bool,
    typer.Option("--formatted", "-f", help="Output human-readable status"),
]


def _die(message: str) -> None:
    print(f"[bold red]Error:[/] {message}")
    raise typer.Exit(1)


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
    except ConfigError as exc:
        _die(str(exc))
    except httpx.HTTPStatusError as exc:
        message = exc.response.text.strip() or str(exc)
        _die(message)
    except httpx.HTTPError as exc:
        _die(str(exc))
