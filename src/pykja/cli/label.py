"""`pykja label` commands."""

import builtins
import json
import re
from typing import Annotated, Optional

import typer

from .. import api
from ._shared import (
    MutationFormattedOption,
    _emit_mutation_result,
    _mutation_payload,
    _run,
    make_app,
)

label_app = make_app(help="Manage labels.")


async def _load_labels() -> list[dict]:
    async with api.vikunja_client() as client:
        labels = await api.get_labels(client)
    return [
        {
            "id": label["id"],
            "title": label["title"],
            "color": label.get("hex_color", ""),
        }
        for label in labels
        if isinstance(label, dict)
        and isinstance(label.get("id"), int)
        and isinstance(label.get("title"), str)
    ]


@label_app.command("ls")
def label_ls():
    """List labels available to the current user."""
    builtins.print(json.dumps(_run(_load_labels())))


@label_app.command("create")
def label_create(
    title: Annotated[str, typer.Argument(help="Label title")],
    color: Annotated[
        Optional[str], typer.Option("--color", "-c", help="Hex color")
    ] = None,
    formatted: MutationFormattedOption = False,
):
    """Create a label."""

    async def _label_create() -> dict:
        payload: dict = {"title": title}
        if color is not None:
            payload["hex_color"] = color

        async with api.vikunja_client() as client:
            return await api.create_label(client, **payload)

    label = _run(_label_create())
    _emit_mutation_result(
        _mutation_payload("label.create", label=label),
        f"[green]+[/green] Created label [bold]{label.get('id')}[/bold]: {label.get('title')}",
        formatted,
    )


@label_app.command("color")
def label_color(
    label_id: Annotated[
        int, typer.Argument(help="Label ID (see `pykja label ls`)", min=1)
    ],
    color: Annotated[
        str, typer.Argument(help="Six-digit hex color, optionally prefixed with #")
    ],
    formatted: MutationFormattedOption = False,
):
    """Change the color of an existing label."""
    color = color.removeprefix("#")
    if not re.fullmatch(r"[0-9a-fA-F]{6}", color):
        raise typer.BadParameter(
            "Expected a six-digit hex color, e.g. ff8800.", param_hint="color"
        )

    async def _label_color() -> dict:
        async with api.vikunja_client() as client:
            return await api.set_label_color(client, label_id, color)

    label = _run(_label_color())
    _emit_mutation_result(
        _mutation_payload("label.color", label=label),
        f"[green]✓[/green] Label [bold]{label_id}[/bold] color changed to #{label['hex_color']}.",
        formatted,
    )
