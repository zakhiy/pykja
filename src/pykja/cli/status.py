"""`pykja status` command."""

import builtins
import json
from typing import Annotated

import typer
from rich import print
from rich.markup import escape

from .. import api
from ..config import require_url
from ._shared import _run


async def _load_status() -> dict:
    async with api.vikunja_client() as client:
        info = await api.get_server_info(client)
        user = await api.get_current_user(client)
    return {
        "url": require_url(),
        "version": info.get("version", ""),
        "username": user.get("username", ""),
    }


def status(
    json_output: Annotated[
        bool, typer.Option("--json", help="Output the status as JSON")
    ] = False,
):
    """Check that VIKUNJA_URL and VIKUNJA_TOKEN work."""
    result = _run(_load_status())
    if json_output:
        builtins.print(json.dumps(result))
    else:
        print(
            f"[green]✓[/green] Connected to {escape(result['url'])} as "
            f"[bold]{escape(result['username'])}[/bold] "
            f"(Vikunja {escape(result['version'])})"
        )
