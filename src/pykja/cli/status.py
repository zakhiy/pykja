"""`pykja status` command."""

import builtins
import json
from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console
from rich.markup import escape

from .. import api
from ..config import require_url
from ..configfile import ENVIRONMENT, setting_source
from ._shared import _run

# soft_wrap keeps long URLs and paths on one line, so they can be copied.
_stdout = Console(soft_wrap=True)


async def _load_status() -> dict:
    async with api.vikunja_client() as client:
        info = await api.get_server_info(client)
        user = await api.get_current_user(client)
    return {
        "url": require_url(),
        "version": info.get("version", ""),
        "username": user.get("username", ""),
        "url_source": setting_source("VIKUNJA_URL"),
        "token_source": setting_source("VIKUNJA_TOKEN"),
    }


def _describe_source(source: str | None) -> str:
    if source is None:
        return "unknown source"
    if source == ENVIRONMENT:
        return ENVIRONMENT
    home = str(Path.home())
    return "~" + source[len(home):] if source.startswith(home + "/") else source


def _sources_line(url_source: str | None, token_source: str | None) -> str:
    url_from = _describe_source(url_source)
    token_from = _describe_source(token_source)
    if url_from == token_from:
        return f"URL and token from {url_from}"
    return f"URL from {url_from}, token from {token_from}"


def status(
    json_output: Annotated[
        bool, typer.Option("--json", help="Output the status as JSON")
    ] = False,
):
    """Check that VIKUNJA_URL and VIKUNJA_TOKEN work."""
    result = _run(_load_status())
    if json_output:
        builtins.print(json.dumps(result))
        return
    _stdout.print(
        f"[green]✓[/green] Connected to {escape(result['url'])} as "
        f"[bold]{escape(result['username'])}[/bold] "
        f"(Vikunja {escape(result['version'])})"
    )
    sources = _sources_line(result["url_source"], result["token_source"])
    _stdout.print(f"[dim]{escape(sources)}[/dim]")
