"""`pykja task` commands."""

import builtins
import json
from typing import Annotated, Optional

import typer
from rich import print

from .. import api
from ..config import PRIORITY_NAMES
from ..normalize import build_task
from ..render import render_tasks
from ._shared import (
    MutationFormattedOption,
    _die,
    _emit_mutation_result,
    _mutation_payload,
    _run,
)
from ._tasks import (
    _affected_buckets,
    _filter_tasks,
    _find_task,
    _flatten_tasks,
    _get_next_bucket,
    _get_previous_bucket,
    _load_projects,
    _load_task,
    _load_task_with_context,
    _normalize_patch_fields,
    _parse_fields,
    _patch_task_fields,
    _position_after,
    _position_before,
    _resolve_bucket,
    _resolve_label_ids,
    _sorted_bucket_tasks,
    _task_position,
)

task_app = typer.Typer(help="Manage tasks on kanban boards.")
task_project_app = typer.Typer(help="Manage task project assignment.")
task_label_app = typer.Typer(help="Manage labels on a task.")
task_app.add_typer(task_project_app, name="project")
task_app.add_typer(task_label_app, name="label")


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
            project_views = await api.get_project_views(client)
            ref = _find_task([project for project, _view_id in project_views], task_id)
            if ref is None:
                _die(f"Task {task_id} not found")

            target = next(
                (
                    (project, view_id)
                    for project, view_id in project_views
                    if project["id"] == project_id
                ),
                None,
            )
            if target is None:
                _die(f"Project {project_id} not found")
            target_project, target_view_id = target

            if bucket_id is None:
                if not target_project["buckets"]:
                    _die(f"Project {project_id} has no buckets")
                target_bucket = target_project["buckets"][0]
            else:
                target_bucket = _resolve_bucket(target_project, bucket_id)
                if target_bucket is None:
                    _die(f"Bucket {bucket_id} not found in project {project_id}")

            # Send the full task: Vikunja clears any field missing from an update.
            await _patch_task_fields(client, task_id, {"project_id": project_id})
            # Vikunja ignores bucket_id when a task changes project, so place it
            # in the target bucket explicitly.
            await api.move_task_to_bucket(
                client,
                project_id=project_id,
                view_id=target_view_id,
                bucket_id=target_bucket["id"],
                task_id=task_id,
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
    archived: Annotated[
        bool,
        typer.Option(
            "--archived",
            help="Include archived projects (projects given by ID are always included)",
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
                include_archived=archived,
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
        _die("action must be add or remove")

    async def _label() -> dict:
        async with api.vikunja_client() as client:
            label_map = await api.get_label_map(client)
            # Fails with Vikunja's "task does not exist" error for unknown IDs.
            await api.get_task(client, task_id)

            label_info = label_map.get(label_name.lower())
            if label_info is None:
                _die(
                    f"Unknown label: {label_name}. "
                    "Create it first with `pykja label create`."
                )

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
