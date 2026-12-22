"""`pykja task subtask` commands."""

import builtins
import json
from typing import Annotated, Optional

import typer

from .. import api
from ..config import PRIORITY_NAMES
from ._shared import (
    MutationFormattedOption,
    _die,
    _emit_mutation_result,
    _mutation_payload,
    _run,
    make_app,
)
from ._tasks import (
    _find_task,
    _load_subtasks,
    _load_task_with_context,
    _patch_task_fields,
    _resolve_label_ids,
    _subtask_bucket_id,
    _subtask_relations,
)

task_subtask_app = make_app(help="Manage subtasks for a task.")


@task_subtask_app.command("ls")
def task_subtask_ls(task_id: Annotated[int, typer.Argument(help="Parent task ID")]):
    """List subtasks for a parent task."""
    builtins.print(json.dumps(_run(_load_subtasks(task_id))))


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
                bucket_id=await _subtask_bucket_id(client, ref["project"], ref["bucket"]),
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
