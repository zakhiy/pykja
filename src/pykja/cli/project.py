"""`pykja project` commands."""

import builtins
import json
from typing import Annotated, Optional

import typer
from rich import print

from .. import api
from ..normalize import get_kanban_view_id, normalize_description
from ..render import render_projects
from ._shared import (
    MutationFormattedOption,
    _die,
    _emit_mutation_result,
    _mutation_payload,
    _run,
    make_app,
)

project_app = make_app(help="Manage projects.")
project_bucket_app = make_app(help="Manage project kanban buckets.")
project_app.add_typer(project_bucket_app, name="bucket")


def _project_catalog(projects: list[dict]) -> list[dict]:
    return [
        {
            "id": project["id"],
            "title": project["title"],
            "color": project["color"],
            "identifier": project["identifier"],
            "description": project["description"],
            "created": project["created"],
            "updated": project["updated"],
            "is_archived": project["is_archived"],
            "is_favorite": project["is_favorite"],
            "parent_project_id": project["parent_project_id"],
            "position": project["position"],
            "view_id": project.get("view_id"),
        }
        for project in projects
    ]


def _project_metadata_from_raw(raw_project: dict) -> dict:
    return {
        "id": raw_project["id"],
        "title": raw_project.get("title", "Unknown"),
        "color": raw_project.get("hex_color", ""),
        "identifier": raw_project.get("identifier", ""),
        "description": normalize_description(raw_project.get("description")),
        "created": raw_project.get("created"),
        "updated": raw_project.get("updated"),
        "is_archived": raw_project.get("is_archived", False),
        "is_favorite": raw_project.get("is_favorite", False),
        "parent_project_id": raw_project.get("parent_project_id"),
        "position": raw_project.get("position"),
        "view_id": get_kanban_view_id(raw_project),
    }


async def _patch_project_fields(client, project_id: int, fields: dict) -> dict:
    current_project = await api.get_project(client, project_id)
    if not current_project:
        _die(f"Project {project_id} not found")

    current_project.update(fields)
    return await api.patch_project(client, project_id, current_project)


async def _load_project_catalog(
    project_ids: list[int] | None = None, *, include_archived: bool = False
) -> list[dict]:
    async with api.vikunja_client() as client:
        raw_projects = await api.get_projects(client, include_archived=include_archived)

    projects: list[dict] = []
    wanted = set(project_ids) if project_ids else None
    for raw_project in raw_projects:
        if not (
            isinstance(raw_project, dict)
            and isinstance(raw_project.get("id"), int)
            and raw_project["id"] > 0
        ):
            continue
        if wanted is not None and raw_project["id"] not in wanted:
            continue
        if not include_archived and raw_project.get("is_archived", False):
            continue

        projects.append(_project_metadata_from_raw(raw_project))

    return _project_catalog(projects)


@project_app.command("ls")
def project_ls(
    project_ids: Annotated[
        Optional[list[int]], typer.Argument(help="Project IDs to filter")
    ] = None,
    archived: Annotated[
        bool, typer.Option("--archived", help="Include archived projects")
    ] = False,
    json_output: Annotated[
        bool, typer.Option("--json", help="Output project metadata as JSON")
    ] = False,
):
    """List project metadata."""
    projects_data = _run(
        _load_project_catalog(project_ids, include_archived=archived)
    )
    if json_output:
        builtins.print(json.dumps(projects_data))
    else:
        print(f"[dim]{len(projects_data)} projects[/dim]")
        render_projects(projects_data)


@project_app.command("create")
def project_create(
    title: Annotated[str, typer.Argument(help="Project title")],
    description: Annotated[
        Optional[str], typer.Option("--description", "-d", help="Project description")
    ] = None,
    color: Annotated[
        Optional[str], typer.Option("--color", "-c", help="Hex color")
    ] = None,
    parent_project_id: Annotated[
        Optional[int], typer.Option("--parent", "-p", help="Parent project ID")
    ] = None,
    favorite: Annotated[
        bool, typer.Option("--favorite", help="Mark project as favorite")
    ] = False,
    formatted: MutationFormattedOption = False,
):
    """Create a new project."""

    async def _project_create() -> dict:
        payload: dict = {"title": title}
        if description is not None:
            payload["description"] = description
        if color is not None:
            payload["hex_color"] = color
        if parent_project_id is not None:
            payload["parent_project_id"] = parent_project_id
        if favorite:
            payload["is_favorite"] = True

        async with api.vikunja_client() as client:
            return await api.create_project(client, **payload)

    project = _run(_project_create())
    _emit_mutation_result(
        _mutation_payload("project.create", project=project),
        f"[green]+[/green] Created project [bold]{project.get('id')}[/bold]: {project.get('title')}",
        formatted,
    )


@project_app.command("rm")
def project_rm(
    project_id: Annotated[int, typer.Argument(help="Project ID to delete")],
    formatted: MutationFormattedOption = False,
):
    """Delete a project permanently."""

    async def _project_rm() -> None:
        async with api.vikunja_client() as client:
            await api.delete_project(client, project_id)

    _run(_project_rm())
    _emit_mutation_result(
        _mutation_payload("project.delete", deleted={"project_id": project_id}),
        f"[green]✗[/green] Project [bold]{project_id}[/bold] deleted.",
        formatted,
    )


def _set_project_archived(project_id: int, archived: bool, formatted: bool) -> None:
    async def _project_patch() -> dict:
        async with api.vikunja_client() as client:
            return await _patch_project_fields(client, project_id, {"is_archived": archived})

    project = _run(_project_patch())
    payload = dict(project) if isinstance(project, dict) else {"id": project_id}
    payload["id"] = payload.get("id", project_id)
    payload["is_archived"] = archived
    verb = "archived" if archived else "unarchived"
    _emit_mutation_result(
        _mutation_payload("project.archive" if archived else "project.unarchive", project=payload),
        f"[green]✓[/green] Project [bold]{project_id}[/bold] {verb}.",
        formatted,
    )


@project_app.command("archive")
def project_archive(
    project_id: Annotated[int, typer.Argument(help="Project ID to archive")],
    formatted: MutationFormattedOption = False,
):
    """Archive a project."""
    _set_project_archived(project_id, True, formatted)


@project_app.command("unarchive")
def project_unarchive(
    project_id: Annotated[int, typer.Argument(help="Project ID to unarchive")],
    formatted: MutationFormattedOption = False,
):
    """Unarchive a project."""
    _set_project_archived(project_id, False, formatted)


@project_bucket_app.command("create")
def project_bucket_create(
    project_id: Annotated[int, typer.Argument(help="Project ID")],
    title: Annotated[str, typer.Argument(help="Bucket title")],
    position: Annotated[
        Optional[float], typer.Option("--position", "-p", help="Bucket position")
    ] = None,
    formatted: MutationFormattedOption = False,
):
    """Create a new bucket on a project's kanban board."""

    async def _project_bucket_create() -> dict:
        async with api.vikunja_client() as client:
            raw_projects = await api.get_projects(client)
            raw_project = next(
                (
                    project
                    for project in raw_projects
                    if isinstance(project, dict) and project.get("id") == project_id
                ),
                None,
            )
            if raw_project is None:
                _die(f"Project {project_id} not found")

            view_id = get_kanban_view_id(raw_project)
            if view_id is None:
                _die(f"Project {project_id} has no kanban view")

            payload: dict = {"title": title}
            if position is not None:
                payload["position"] = position

            return await api.create_bucket(
                client,
                project_id=project_id,
                view_id=view_id,
                **payload,
            )

    bucket = _run(_project_bucket_create())
    _emit_mutation_result(
        _mutation_payload("project.bucket.create", bucket=bucket),
        f"[green]+[/green] Created bucket [bold]{bucket.get('id')}[/bold]: {bucket.get('title')}",
        formatted,
    )
