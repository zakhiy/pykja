import asyncio
import builtins
import json
import re
from typing import Annotated, Optional

import httpx
import typer
from rich import print

from . import api
from .config import ConfigError, PRIORITY_NAMES
from .models import Bucket, Project, Task
from .normalize import build_task, get_kanban_view_id, normalize_description
from .render import render_projects, render_tasks

app = typer.Typer(
    name="pykja",
    help="Vikunja CLI using direct API calls.",
    no_args_is_help=True,
)
project_app = typer.Typer(help="Manage projects.")
project_bucket_app = typer.Typer(help="Manage project buckets.")
task_app = typer.Typer(help="Manage tasks.")
label_app = typer.Typer(help="Manage labels.")
task_project_app = typer.Typer(help="Manage task project assignment.")
task_label_app = typer.Typer(help="Manage labels on a task.")
task_subtask_app = typer.Typer(help="Manage subtasks for a task.")

app.add_typer(project_app, name="project")
app.add_typer(task_app, name="task")
app.add_typer(label_app, name="label")
project_app.add_typer(project_bucket_app, name="bucket")
task_app.add_typer(task_project_app, name="project")
task_app.add_typer(task_label_app, name="label")
task_app.add_typer(task_subtask_app, name="subtask")

POSITION_GAP = 65536.0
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


def _filter_projects(
    projects: list[Project], project_ids: list[int] | None
) -> list[Project]:
    if not project_ids:
        return projects
    wanted = set(project_ids)
    return [project for project in projects if project["id"] in wanted]


def _visible_projects(projects: list[Project]) -> list[Project]:
    visible_projects: list[Project] = []
    for project in projects:
        visible_buckets: list[Bucket] = []
        for bucket in project["buckets"]:
            visible_buckets.append(
                {
                    "id": bucket["id"],
                    "title": bucket["title"],
                    "tasks": list(bucket["tasks"]),
                }
            )
        visible_projects.append(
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
                "buckets": visible_buckets,
            }
        )
    return visible_projects


def _flatten_tasks(projects: list[Project]) -> list[dict]:
    flat_tasks = []
    for project in projects:
        for bucket in project.get("buckets", []):
            for task in bucket.get("tasks", []):
                task_payload = dict(task)
                task_payload["project_id"] = project["id"]
                task_payload["project"] = project["title"]
                task_payload["project_color"] = project["color"]
                task_payload["bucket_id"] = bucket["id"]
                task_payload["bucket"] = bucket["title"]
                flat_tasks.append(task_payload)
    return flat_tasks


def _task_matches_filters(
    task: Task,
    *,
    title: str | None = None,
    labels: list[str] | None = None,
    due_date: str | None = None,
) -> bool:
    if title and title.lower() not in task["title"].lower():
        return False

    if labels:
        task_labels = {label.lower() for label in task.get("labels", [])}
        if not all(label.lower() in task_labels for label in labels):
            return False

    if due_date:
        task_due_date = task.get("due_date")
        if task_due_date is None or not task_due_date.startswith(due_date):
            return False

    return True


def _filter_tasks(
    projects: list[Project],
    *,
    title: str | None = None,
    labels: list[str] | None = None,
    due_date: str | None = None,
) -> list[Project]:
    if not title and not labels and not due_date:
        return projects

    filtered_projects: list[Project] = []
    for project in projects:
        filtered_buckets: list[Bucket] = []
        for bucket in project["buckets"]:
            filtered_buckets.append(
                {
                    "id": bucket["id"],
                    "title": bucket["title"],
                    "tasks": [
                        task
                        for task in bucket["tasks"]
                        if _task_matches_filters(
                            task, title=title, labels=labels, due_date=due_date
                        )
                    ],
                }
            )

        filtered_projects.append(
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
                "buckets": filtered_buckets,
            }
        )

    return filtered_projects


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


def _find_task(projects: list[Project], task_id: int):
    for project in projects:
        for bucket_index, bucket in enumerate(project["buckets"]):
            for task in bucket["tasks"]:
                if task["id"] == task_id:
                    return {
                        "project": project,
                        "bucket": bucket,
                        "bucket_index": bucket_index,
                        "task": task,
                    }
    return None


def _task_with_context(
    raw_task: dict,
    project_views: list[tuple[Project, int]],
    *,
    raw_description: bool = False,
) -> dict:
    task = build_task(raw_task, normalize_html_description=not raw_description)
    ref = _find_task([project for project, _view_id in project_views], task["id"])
    result = dict(task)
    if ref is not None:
        result["project_id"] = ref["project"]["id"]
        result["project"] = ref["project"]["title"]
        result["project_color"] = ref["project"]["color"]
        result["bucket_id"] = ref["bucket"]["id"]
        result["bucket"] = ref["bucket"]["title"]
    return result


async def _load_task_with_context(client, task_id: int) -> dict:
    raw_task = await api.get_task(client, task_id)
    project_views = await api.get_project_views(client)
    return _task_with_context(raw_task, project_views)


async def _affected_buckets(
    client,
    *,
    project_ids: set[int],
    bucket_ids: set[int],
) -> list[dict]:
    project_views = await api.get_project_views(client, project_ids=project_ids)
    affected = []
    for project, _view_id in project_views:
        for bucket in project["buckets"]:
            if bucket["id"] not in bucket_ids:
                continue
            affected.append(
                {
                    "project_id": project["id"],
                    "bucket_id": bucket["id"],
                    "title": bucket["title"],
                    "task_ids": [task["id"] for task in bucket["tasks"]],
                }
            )
    return affected


async def _subtask_relations(client, parent_task_id: int) -> dict:
    raw_task = await api.get_task(client, parent_task_id, expand=["subtasks"])
    return {
        "subtask": [
            {
                "id": task["id"],
                "title": task["title"],
                "done": task["done"],
            }
            for task in _normalize_related_tasks(raw_task, "subtask")
        ]
    }


async def _load_raw_task_patch_payload(client, task_id: int) -> dict:
    current_task = await api.get_task(client, task_id)
    project_id = current_task.get("project_id")
    if not isinstance(project_id, int) or project_id <= 0:
        return current_task

    for raw_project, _view_id, raw_buckets in await api.get_project_views_raw(
        client, project_ids={project_id}
    ):
        for raw_bucket in raw_buckets:
            for raw_task in raw_bucket.get("tasks") or []:
                if raw_task.get("id") != task_id:
                    continue
                payload = dict(raw_task)
                payload["project_id"] = raw_project["id"]
                payload["bucket_id"] = raw_bucket["id"]
                return payload

    return current_task


def _get_next_bucket(project: Project, bucket_index: int) -> Bucket | None:
    buckets = project["buckets"]
    if not buckets or bucket_index < 0 or bucket_index >= len(buckets):
        return None
    return buckets[(bucket_index + 1) % len(buckets)]


def _get_previous_bucket(project: Project, bucket_index: int) -> Bucket | None:
    buckets = project["buckets"]
    if not buckets or bucket_index < 0 or bucket_index >= len(buckets):
        return None
    return buckets[(bucket_index - 1) % len(buckets)]


def _find_bucket(project: Project, bucket_id: int) -> Bucket | None:
    return next(
        (bucket for bucket in project["buckets"] if bucket["id"] == bucket_id), None
    )


def _resolve_bucket(project: Project, bucket_ref: str | None) -> Bucket | None:
    if bucket_ref is None:
        return None

    if bucket_ref.isdigit():
        return _find_bucket(project, int(bucket_ref))

    lowered_ref = bucket_ref.lower()
    return next(
        (bucket for bucket in project["buckets"] if bucket["title"].lower() == lowered_ref),
        None,
    )


def _task_position(raw_task: dict, fallback_index: int) -> float:
    position = raw_task.get("position")
    if isinstance(position, (int, float)):
        return float(position)
    return float((fallback_index + 1) * POSITION_GAP)


def _normalize_related_tasks(raw_task: dict, relation_kind: str) -> list[dict]:
    related = raw_task.get("related_tasks") or {}
    if not isinstance(related, dict):
        return []
    items = related.get(relation_kind) or []
    if not isinstance(items, list):
        return []
    return [
        build_task(item)
        for item in items
        if isinstance(item, dict) and isinstance(item.get("id"), int)
    ]


def _sorted_bucket_tasks(raw_bucket: dict) -> list[dict]:
    tasks = [task for task in raw_bucket.get("tasks") or [] if isinstance(task, dict)]
    indexed_tasks = list(enumerate(tasks))
    return [
        task
        for _index, task in sorted(
            indexed_tasks,
            key=lambda pair: (_task_position(pair[1], pair[0]), pair[0]),
        )
    ]


def _position_before(sorted_tasks: list[dict], index: int) -> float:
    current = _task_position(sorted_tasks[index], index)
    if index == 0:
        return current - POSITION_GAP
    previous = _task_position(sorted_tasks[index - 1], index - 1)
    if previous == current:
        return current - 1.0
    return (previous + current) / 2.0


def _position_after(sorted_tasks: list[dict], index: int) -> float:
    current = _task_position(sorted_tasks[index], index)
    if index == len(sorted_tasks) - 1:
        return current + POSITION_GAP
    following = _task_position(sorted_tasks[index + 1], index + 1)
    if following == current:
        return current + 1.0
    return (current + following) / 2.0


def _parse_fields(fields: list[str]) -> dict:
    parsed: dict = {}
    for field in fields:
        if "=" not in field:
            _die(f"Bad format: {field!r} — use key=value")
        key, _, value = field.partition("=")
        lowered = value.lower()
        if lowered == "true":
            parsed[key] = True
            continue
        if lowered == "false":
            parsed[key] = False
            continue
        if lowered in ("none", "null"):
            parsed[key] = None
            continue
        try:
            parsed[key] = int(value)
            continue
        except ValueError:
            pass
        try:
            parsed[key] = float(value)
        except ValueError:
            parsed[key] = value
    return parsed


def _normalize_patch_fields(fields: dict) -> dict:
    if not fields:
        _die("No fields provided")

    remote_fields = dict(fields)
    if "priority" in remote_fields and isinstance(remote_fields["priority"], str):
        key = remote_fields["priority"].lower().strip()
        if key not in PRIORITY_NAMES:
            _die(f"Unknown priority. Valid: {list(PRIORITY_NAMES.keys())}")
        remote_fields["priority"] = PRIORITY_NAMES[key]
    return remote_fields


async def _patch_task_fields(client, task_id: int, fields: dict) -> dict:
    current_task = await _load_raw_task_patch_payload(client, task_id)
    if not current_task:
        _die(f"Task {task_id} not found")

    current_task.update(fields)
    return await api.patch_task(client, task_id, current_task)


async def _resolve_label_ids(client, labels: list[str]) -> list[int]:
    if not labels:
        return []

    label_map = await api.get_label_map(client)
    label_ids: list[int] = []
    for label in labels:
        label_info = label_map.get(label.lower())
        if label_info is None:
            _die(f"Unknown label: {label}. Create it first with `pykja label create`.")
        label_ids.append(label_info["id"])
    return label_ids


async def _patch_project_fields(client, project_id: int, fields: dict) -> dict:
    current_project = await api.get_project(client, project_id)
    if not current_project:
        _die(f"Project {project_id} not found")

    current_project.update(fields)
    return await api.patch_project(client, project_id, current_project)


async def _load_projects(
    project_ids: list[int] | None = None,
    *,
    hydrate_tasks: bool = False,
    raw_description: bool = False,
) -> list[Project]:
    selected_project_ids = set(project_ids) if project_ids else None
    async with api.vikunja_client() as client:
        projects = await api.get_projects_snapshot(
            client,
            project_ids=selected_project_ids,
            hydrate_tasks=hydrate_tasks,
            normalize_task_descriptions=not raw_description,
        )
    return _visible_projects(_filter_projects(projects, project_ids))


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


async def _load_task(task_id: int, *, raw_description: bool = False) -> dict:
    async with api.vikunja_client() as client:
        raw_task = await api.get_task(client, task_id)
        project_views = await api.get_project_views(client)
    return _task_with_context(
        raw_task,
        project_views,
        raw_description=raw_description,
    )


async def _load_subtasks(task_id: int) -> list[dict]:
    async with api.vikunja_client() as client:
        raw_task = await api.get_task(client, task_id, expand=["subtasks"])
    return [dict(task) for task in _normalize_related_tasks(raw_task, "subtask")]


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


@task_app.command("get")
def task_get(
    task_id: Annotated[int, typer.Argument(help="Task ID")],
    raw_description: Annotated[
        bool,
        typer.Option(
            "--raw-description",
            help="Return raw task description without HTML normalization",
        ),
    ] = False,
):
    """Show a single task with project and bucket context."""
    builtins.print(json.dumps(_run(_load_task(task_id, raw_description=raw_description))))


@task_project_app.command("set")
def task_project_set(
    task_id: Annotated[int, typer.Argument(help="Task ID")],
    project_id: Annotated[int, typer.Argument(help="Destination project ID")],
    bucket_id: Annotated[
        Optional[str], typer.Option("--bucket", "-b", help="Destination bucket ID or title")
    ] = None,
    formatted: MutationFormattedOption = False,
):
    """Move a task to another project."""

    async def _task_project_set() -> dict:
        async with api.vikunja_client() as client:
            projects = await api.get_projects_snapshot(client)
            ref = _find_task(projects, task_id)
            if ref is None:
                _die(f"Task {task_id} not found")

            target_project = next(
                (project for project in projects if project["id"] == project_id), None
            )
            if target_project is None:
                _die(f"Project {project_id} not found")

            target_bucket_id = bucket_id
            if target_bucket_id is None:
                if not target_project["buckets"]:
                    _die(f"Project {project_id} has no buckets")
                target_bucket_id = target_project["buckets"][0]["id"]
            else:
                target_bucket = _resolve_bucket(target_project, target_bucket_id)
                if target_bucket is None:
                    _die(f"Bucket {target_bucket_id} not found in project {project_id}")
                target_bucket_id = target_bucket["id"]

            await api.patch_task(
                client,
                task_id,
                {"project_id": project_id, "bucket_id": target_bucket_id},
            )

            return _mutation_payload(
                "task.project.set",
                task=await _load_task_with_context(client, task_id),
            )

    result = _run(_task_project_set())
    _emit_mutation_result(
        result,
        f"[green]→[/green] Task [bold]{task_id}[/bold] moved to project [bold]{result['task']['project']}[/bold].",
        formatted,
    )


@task_subtask_app.command("ls")
def task_subtask_ls(task_id: Annotated[int, typer.Argument(help="Parent task ID")]):
    """List subtasks for a parent task."""
    builtins.print(json.dumps(_run(_load_subtasks(task_id))))


@task_app.command("ls")
def task_ls(
    projects: Annotated[
        Optional[list[int]], typer.Argument(help="Project IDs to filter")
    ] = None,
    title: Annotated[
        Optional[str], typer.Option("--title", help="Filter tasks by title substring")
    ] = None,
    labels: Annotated[
        Optional[list[str]],
        typer.Option("--label", "-l", help="Filter tasks by label", case_sensitive=False),
    ] = None,
    due_date: Annotated[
        Optional[str],
        typer.Option(
            "--due-date",
            help="Filter tasks by due date prefix (for example 2026-04-20)",
        ),
    ] = None,
    fresh: Annotated[
        bool,
        typer.Option(
            "--fresh",
            help="Hydrate each task with full task details before listing",
        ),
    ] = False,
    raw_description: Annotated[
        bool,
        typer.Option(
            "--raw-description",
            help="Return raw task descriptions without HTML normalization",
        ),
    ] = False,
    formatted: Annotated[
        bool, typer.Option("--formatted", "-f", help="Output formatted table")
    ] = False,
    nested: Annotated[
        bool,
        typer.Option(
            "--nested", "-n", help="Output nested JSON (projects > buckets > tasks)"
        ),
    ] = False,
):
    """List tasks directly from Vikunja."""
    hydrate_tasks = fresh
    projects_data = _filter_tasks(
        _run(
            _load_projects(
                projects,
                hydrate_tasks=hydrate_tasks,
                raw_description=raw_description,
            )
        ),
        title=title,
        labels=labels,
        due_date=due_date,
    )
    if nested:
        builtins.print(json.dumps({"projects": projects_data}))
    elif not formatted:
        builtins.print(json.dumps(_flatten_tasks(projects_data)))
    else:
        flat_tasks = _flatten_tasks(projects_data)
        print(f"[dim]{len(flat_tasks)} tasks[/dim]")
        render_tasks(flat_tasks)


@task_app.command("done")
def task_done(
    task_id: Annotated[int, typer.Argument(help="Task ID to mark done")],
    formatted: MutationFormattedOption = False,
):
    """Mark a task as done."""

    async def _done() -> dict:
        async with api.vikunja_client() as client:
            await _patch_task_fields(client, task_id, {"done": True})
            return _mutation_payload(
                "task.done",
                task=await _load_task_with_context(client, task_id),
            )

    result = _run(_done())
    _emit_mutation_result(
        result,
        f"[green]✓[/green] Task [bold]{task_id}[/bold] marked done.",
        formatted,
    )


@task_app.command("reopen")
def task_reopen(
    task_id: Annotated[int, typer.Argument(help="Task ID to reopen")],
    formatted: MutationFormattedOption = False,
):
    """Mark a task as not done."""

    async def _reopen() -> dict:
        async with api.vikunja_client() as client:
            await _patch_task_fields(client, task_id, {"done": False})
            return _mutation_payload(
                "task.reopen",
                task=await _load_task_with_context(client, task_id),
            )

    result = _run(_reopen())
    _emit_mutation_result(
        result,
        f"[green]↺[/green] Task [bold]{task_id}[/bold] reopened.",
        formatted,
    )


@task_app.command("move")
def task_move(
    task_id: Annotated[int, typer.Argument(help="Task ID to advance to next bucket")],
    bucket_id: Annotated[
        Optional[str], typer.Option("--bucket", "-b", help="Destination bucket ID or title")
    ] = None,
    previous: Annotated[
        bool,
        typer.Option("--previous", "--back", help="Move to the previous bucket"),
    ] = False,
    position: Annotated[
        Optional[float],
        typer.Option("--position", "-p", help="Position within the project view"),
    ] = None,
    formatted: MutationFormattedOption = False,
):
    """Move a task to the next or a specific bucket."""

    if previous and bucket_id is not None:
        _die("Use either --bucket or --previous, not both")

    async def _move() -> dict:
        async with api.vikunja_client() as client:
            project_views = await api.get_project_views(client)
            projects = [project for project, _view_id in project_views]
            ref = _find_task(projects, task_id)
            if ref is None:
                _die(f"Task {task_id} not found")
            source_project_id = ref["project"]["id"]
            source_bucket_id = ref["bucket"]["id"]
            target_bucket = None
            if bucket_id is None:
                bucket_resolver = _get_previous_bucket if previous else _get_next_bucket
                target_bucket = bucket_resolver(ref["project"], ref["bucket_index"])
                if target_bucket is None:
                    _die("Cannot determine target bucket")
            else:
                target_bucket = _resolve_bucket(ref["project"], bucket_id)
                if target_bucket is None:
                    _die(
                        f"Bucket {bucket_id} not found in project {ref['project']['id']}"
                    )
            view_id = next(
                (
                    view
                    for project, view in project_views
                    if project["id"] == ref["project"]["id"]
                ),
                None,
            )
            if view_id is None:
                _die(f"Project view for task {task_id} not found")
            await api.move_task_to_bucket(
                client,
                project_id=source_project_id,
                view_id=view_id,
                bucket_id=target_bucket["id"],
                task_id=task_id,
            )

            if position is not None:
                await api.update_task_position(
                    client,
                    task_id=task_id,
                    view_id=view_id,
                    position=position,
                )

            return _mutation_payload(
                "task.move",
                task=await _load_task_with_context(client, task_id),
                affected_buckets=await _affected_buckets(
                    client,
                    project_ids={source_project_id},
                    bucket_ids={source_bucket_id, target_bucket["id"]},
                ),
            )

    result = _run(_move())
    _emit_mutation_result(
        result,
        f"[green]→[/green] Task [bold]{task_id}[/bold] moved to [bold]{result['task']['bucket']}[/bold].",
        formatted,
    )


@task_app.command("order")
def task_order(
    task_id: Annotated[int, typer.Argument(help="Task ID to reorder")],
    before: Annotated[
        Optional[int], typer.Option("--before", help="Place before another task ID")
    ] = None,
    after: Annotated[
        Optional[int], typer.Option("--after", help="Place after another task ID")
    ] = None,
    top: Annotated[
        bool, typer.Option("--top", help="Move task to the top of its bucket")
    ] = False,
    bottom: Annotated[
        bool, typer.Option("--bottom", help="Move task to the bottom of its bucket")
    ] = False,
    formatted: MutationFormattedOption = False,
):
    """Reorder a task within its current bucket."""

    chosen = [before is not None, after is not None, top, bottom]
    if sum(chosen) != 1:
        _die("Choose exactly one of --before, --after, --top, or --bottom")

    async def _order() -> dict:
        async with api.vikunja_client() as client:
            project_views = await api.get_project_views_raw(client)

            source_bucket = None
            source_project_id = None
            source_view_id = None
            for raw_project, view_id, raw_buckets in project_views:
                for raw_bucket in raw_buckets:
                    sorted_tasks = _sorted_bucket_tasks(raw_bucket)
                    if any(task.get("id") == task_id for task in sorted_tasks):
                        source_bucket = {**raw_bucket, "tasks": sorted_tasks}
                        source_project_id = raw_project["id"]
                        source_view_id = view_id
                        break
                if source_bucket is not None:
                    break

            if source_bucket is None or source_project_id is None or source_view_id is None:
                _die(f"Task {task_id} not found")

            sorted_tasks = source_bucket["tasks"]
            source_index = next(
                index
                for index, task in enumerate(sorted_tasks)
                if task.get("id") == task_id
            )

            if top:
                position = _position_before(sorted_tasks, 0)
            elif bottom:
                position = _position_after(sorted_tasks, len(sorted_tasks) - 1)
            elif before is not None:
                target_index = next(
                    (
                        index
                        for index, task in enumerate(sorted_tasks)
                        if task.get("id") == before
                    ),
                    None,
                )
                if target_index is None:
                    _die(f"Task {before} is not in the same bucket")
                if before == task_id:
                    _die("Cannot order a task relative to itself")
                position = _position_before(sorted_tasks, target_index)
            else:
                target_index = next(
                    (
                        index
                        for index, task in enumerate(sorted_tasks)
                        if task.get("id") == after
                    ),
                    None,
                )
                if target_index is None:
                    _die(f"Task {after} is not in the same bucket")
                if after == task_id:
                    _die("Cannot order a task relative to itself")
                position = _position_after(sorted_tasks, target_index)

            current_position = _task_position(sorted_tasks[source_index], source_index)
            if position == current_position:
                return _mutation_payload(
                    "task.order",
                    task=await _load_task_with_context(client, task_id),
                    affected_buckets=await _affected_buckets(
                        client,
                        project_ids={source_project_id},
                        bucket_ids={source_bucket["id"]},
                    ),
                )

            await api.update_task_position(
                client,
                task_id=task_id,
                view_id=source_view_id,
                position=position,
            )
            return _mutation_payload(
                "task.order",
                task=await _load_task_with_context(client, task_id),
                affected_buckets=await _affected_buckets(
                    client,
                    project_ids={source_project_id},
                    bucket_ids={source_bucket["id"]},
                ),
            )

    result = _run(_order())
    _emit_mutation_result(
        result,
        f"[green]⇅[/green] Task [bold]{task_id}[/bold] reordered.",
        formatted,
    )


@task_app.command("rm")
def task_rm(
    task_id: Annotated[int, typer.Argument(help="Task ID to delete")],
    formatted: MutationFormattedOption = False,
):
    """Delete a task permanently."""

    async def _rm() -> dict:
        async with api.vikunja_client() as client:
            project_views = await api.get_project_views(client)
            ref = _find_task([project for project, _view_id in project_views], task_id)
            if ref is None:
                _die(f"Task {task_id} not found")
            project_id = ref["project"]["id"]
            bucket_id = ref["bucket"]["id"]
            await api.delete_task(client, task_id)
            return _mutation_payload(
                "task.delete",
                deleted={"task_id": task_id},
                affected_buckets=await _affected_buckets(
                    client,
                    project_ids={project_id},
                    bucket_ids={bucket_id},
                ),
            )

    result = _run(_rm())
    _emit_mutation_result(
        result,
        f"[green]✗[/green] Task [bold]{task_id}[/bold] deleted.",
        formatted,
    )


@task_app.command("patch")
def task_patch(
    task_id: Annotated[int, typer.Argument(help="Task ID to patch")],
    fields: Annotated[list[str], typer.Argument(help="Fields as key=value pairs")],
    no_context: Annotated[
        bool,
        typer.Option("--no-context", help="Skip task context refresh after mutation"),
    ] = False,
    formatted: MutationFormattedOption = False,
):
    """
    Patch task fields.

    Examples:

      pykja task patch 1337 priority=urgent

      pykja task patch 1337 title="Fix login" due_date=2026-03-25T00:00:00Z
    """
    parsed = _parse_fields(fields)
    remote_fields = _normalize_patch_fields(parsed)

    async def _patch() -> dict:
        async with api.vikunja_client() as client:
            await _patch_task_fields(client, task_id, remote_fields)
            if no_context:
                return _mutation_payload(
                    "task.patch",
                    task={"id": task_id},
                    patched=parsed,
                )
            return _mutation_payload(
                "task.patch",
                task=await _load_task_with_context(client, task_id),
                patched=parsed,
            )

    result = _run(_patch())
    _emit_mutation_result(
        result,
        f"[green]✓[/green] Task [bold]{task_id}[/bold] patched: {parsed}",
        formatted,
    )


def _task_label_command(
    task_id: int, action: str, label_name: str, formatted: bool
) -> None:
    if action not in ("add", "remove"):
        print("[red]Error:[/] action must be [bold]add[/bold] or [bold]remove[/bold]")
        raise typer.Exit(1)

    async def _label() -> dict:
        async with api.vikunja_client() as client:
            label_map = await api.get_label_map(client)
            ref = _find_task(await api.get_projects_snapshot(client), task_id)
            if ref is None:
                _die(f"Task {task_id} not found")

            label_info = label_map.get(label_name.lower())
            if label_info is None:
                _die("Unknown label.")

            if action == "add":
                await api.add_label(client, task_id, label_info["id"])
                mutation = "task.label.add"
            else:
                await api.remove_label(client, task_id, label_info["id"])
                mutation = "task.label.remove"

            return _mutation_payload(
                mutation,
                task=await _load_task_with_context(client, task_id),
            )

    result = _run(_label())
    verb = "added to" if action == "add" else "removed from"
    _emit_mutation_result(
        result,
        f"[green]✓[/green] Label [bold]{label_name}[/bold] {verb} task [bold]{task_id}[/bold]. Labels: {result['task']['labels']}",
        formatted,
    )


@task_label_app.command("add")
def task_label_add(
    task_id: Annotated[int, typer.Argument(help="Task ID")],
    label_name: Annotated[
        str, typer.Argument(metavar="label", help="Label name (case-insensitive)")
    ],
    formatted: MutationFormattedOption = False,
):
    """Add a label to a task."""
    _task_label_command(
        task_id=task_id, action="add", label_name=label_name, formatted=formatted
    )


@task_label_app.command("rm")
def task_label_rm(
    task_id: Annotated[int, typer.Argument(help="Task ID")],
    label_name: Annotated[
        str, typer.Argument(metavar="label", help="Label name (case-insensitive)")
    ],
    formatted: MutationFormattedOption = False,
):
    """Remove a label from a task."""
    _task_label_command(
        task_id=task_id, action="remove", label_name=label_name, formatted=formatted
    )


@task_app.command("create")
def task_create(
    project_id: Annotated[int, typer.Argument(help="Project ID")],
    title: Annotated[str, typer.Argument(help="Task title")],
    bucket_id: Annotated[
        Optional[str],
        typer.Option("--bucket", "-b", help="Bucket ID or title (defaults to first bucket)"),
    ] = None,
    priority: Annotated[
        Optional[str],
        typer.Option("--priority", "-p", help="Priority (low, medium, high, urgent)"),
    ] = None,
    labels: Annotated[
        Optional[str], typer.Option("--labels", "-l", help="Labels (comma-separated)")
    ] = None,
    due_date: Annotated[
        Optional[str], typer.Option("--due-date", "-d", help="Due date (ISO format)")
    ] = None,
    no_context: Annotated[
        bool,
        typer.Option("--no-context", help="Skip task context refresh after mutation"),
    ] = False,
    formatted: MutationFormattedOption = False,
):
    """Create a new task."""

    async def _create() -> dict:
        async with api.vikunja_client() as client:
            target_bucket_id = bucket_id
            if target_bucket_id is None:
                projects = await api.get_projects_snapshot(client)
                project = next(
                    (item for item in projects if item["id"] == project_id), None
                )
                if project is None:
                    _die(f"Project {project_id} not found")
                if not project["buckets"]:
                    _die("Project has no buckets")
                target_bucket_id = project["buckets"][0]["id"]
            elif target_bucket_id.isdigit():
                target_bucket_id = int(target_bucket_id)
            else:
                projects = await api.get_projects_snapshot(client)
                project = next((item for item in projects if item["id"] == project_id), None)
                if project is None:
                    _die(f"Project {project_id} not found")
                target_bucket = _resolve_bucket(project, target_bucket_id)
                if target_bucket is None:
                    _die(f"Bucket {target_bucket_id} not found in project {project_id}")
                target_bucket_id = target_bucket["id"]

            requested_labels = []
            label_ids: list[int] = []
            payload: dict = {}
            if priority:
                priority_name = priority.lower().strip()
                if priority_name not in PRIORITY_NAMES:
                    _die(f"Unknown priority. Valid: {list(PRIORITY_NAMES.keys())}")
                payload["priority"] = PRIORITY_NAMES[priority_name]
            if labels:
                requested_labels = [label.strip() for label in labels.split(",") if label.strip()]
                label_ids = await _resolve_label_ids(client, requested_labels)
            if due_date:
                payload["due_date"] = due_date

            raw_task = await api.create_task(
                client,
                project_id=project_id,
                title=title,
                bucket_id=target_bucket_id,
                **payload,
            )
            if requested_labels and raw_task.get("id") is not None:
                for label_id in label_ids:
                    await api.add_label(client, raw_task["id"], label_id)
            if due_date and raw_task.get("id") is not None and not no_context:
                await _patch_task_fields(client, raw_task["id"], {"due_date": due_date})
            if raw_task.get("id") is not None and (requested_labels or due_date) and not no_context:
                raw_task = await api.get_task(client, raw_task["id"])
            if no_context:
                return _mutation_payload("task.create", task=build_task(raw_task))
            return _mutation_payload(
                "task.create",
                task=await _load_task_with_context(client, raw_task["id"]),
            )

    result = _run(_create())
    _emit_mutation_result(
        result,
        f"[green]+[/green] Created task [bold]{result['task'].get('id')}[/bold]: {result['task'].get('title')}",
        formatted,
    )


@task_subtask_app.command("create")
def task_subtask_create(
    parent_task_id: Annotated[int, typer.Argument(help="Parent task ID")],
    title: Annotated[str, typer.Argument(help="Subtask title")],
    priority: Annotated[
        Optional[str],
        typer.Option("--priority", "-p", help="Priority (low, medium, high, urgent)"),
    ] = None,
    labels: Annotated[
        Optional[str], typer.Option("--labels", "-l", help="Labels (comma-separated)")
    ] = None,
    due_date: Annotated[
        Optional[str], typer.Option("--due-date", "-d", help="Due date (ISO format)")
    ] = None,
    formatted: MutationFormattedOption = False,
):
    """Create a new subtask under an existing task."""

    async def _create_subtask() -> dict:
        async with api.vikunja_client() as client:
            project_views = await api.get_project_views(client)
            ref = _find_task(
                [project for project, _view_id in project_views], parent_task_id
            )
            if ref is None:
                _die(f"Parent task {parent_task_id} not found")

            requested_labels = []
            label_ids: list[int] = []
            payload: dict = {}
            if priority:
                priority_name = priority.lower().strip()
                if priority_name not in PRIORITY_NAMES:
                    _die(f"Unknown priority. Valid: {list(PRIORITY_NAMES.keys())}")
                payload["priority"] = PRIORITY_NAMES[priority_name]
            if labels:
                requested_labels = [label.strip() for label in labels.split(",") if label.strip()]
                label_ids = await _resolve_label_ids(client, requested_labels)
            if due_date:
                payload["due_date"] = due_date

            raw_task = await api.create_task(
                client,
                project_id=ref["project"]["id"],
                title=title,
                bucket_id=ref["bucket"]["id"],
                **payload,
            )
            if requested_labels and raw_task.get("id") is not None:
                for label_id in label_ids:
                    await api.add_label(client, raw_task["id"], label_id)
            if due_date and raw_task.get("id") is not None:
                await _patch_task_fields(client, raw_task["id"], {"due_date": due_date})
            if raw_task.get("id") is not None and (requested_labels or due_date):
                raw_task = await api.get_task(client, raw_task["id"])
            await api.create_task_relation(
                client,
                task_id=parent_task_id,
                other_task_id=raw_task["id"],
                relation_kind="subtask",
            )
            return _mutation_payload(
                "task.subtask.create",
                parent_id=parent_task_id,
                task=await _load_task_with_context(client, raw_task["id"]),
                relations=await _subtask_relations(client, parent_task_id),
            )

    result = _run(_create_subtask())
    _emit_mutation_result(
        result,
        f"[green]+[/green] Created subtask [bold]{result['task']['id']}[/bold]: {result['task']['title']}",
        formatted,
    )


@task_subtask_app.command("add")
def task_subtask_add(
    parent_task_id: Annotated[int, typer.Argument(help="Parent task ID")],
    task_id: Annotated[int, typer.Argument(help="Existing child task ID")],
    formatted: MutationFormattedOption = False,
):
    """Link an existing task as a subtask."""

    async def _subtask_add() -> dict:
        async with api.vikunja_client() as client:
            await api.create_task_relation(
                client,
                task_id=parent_task_id,
                other_task_id=task_id,
                relation_kind="subtask",
            )
            return _mutation_payload(
                "task.subtask.add",
                parent_id=parent_task_id,
                task=await _load_task_with_context(client, task_id),
                relations=await _subtask_relations(client, parent_task_id),
            )

    result = _run(_subtask_add())
    _emit_mutation_result(
        result,
        f"[green]↳[/green] Task [bold]{task_id}[/bold] linked under [bold]{parent_task_id}[/bold].",
        formatted,
    )


@task_subtask_app.command("rm")
def task_subtask_rm(
    parent_task_id: Annotated[int, typer.Argument(help="Parent task ID")],
    task_id: Annotated[int, typer.Argument(help="Child task ID")],
    formatted: MutationFormattedOption = False,
):
    """Remove a subtask relation."""

    async def _subtask_rm() -> dict:
        async with api.vikunja_client() as client:
            await api.delete_task_relation(
                client,
                task_id=parent_task_id,
                other_task_id=task_id,
                relation_kind="subtask",
            )
            return _mutation_payload(
                "task.subtask.remove",
                parent_id=parent_task_id,
                task=await _load_task_with_context(client, task_id),
                relations=await _subtask_relations(client, parent_task_id),
            )

    result = _run(_subtask_rm())
    _emit_mutation_result(
        result,
        f"[green]−[/green] Subtask [bold]{task_id}[/bold] unlinked from [bold]{parent_task_id}[/bold].",
        formatted,
    )
