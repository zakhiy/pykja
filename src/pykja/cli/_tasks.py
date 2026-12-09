"""Kanban board helpers: locating tasks and buckets, ordering, and patching."""

from .. import api
from ..config import PRIORITY_NAMES
from ..models import Bucket, Project, Task
from ..normalize import build_task
from ._shared import _die

POSITION_GAP = 65536.0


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


async def _subtask_bucket_id(client, project: Project, parent_bucket: Bucket) -> int:
    """Bucket for a new subtask: the parent's, unless that is the done bucket.

    Vikunja marks every task in the done bucket as done, so a subtask of a
    finished task goes to the board's default bucket instead.
    """
    raw_project = await api.get_project(client, project["id"])
    view = next(
        (
            view
            for view in raw_project.get("views") or []
            if isinstance(view, dict) and view.get("view_kind") == "kanban"
        ),
        {},
    )
    done_bucket_id = view.get("done_bucket_id")
    if not done_bucket_id or parent_bucket["id"] != done_bucket_id:
        return parent_bucket["id"]

    bucket_ids = [bucket["id"] for bucket in project["buckets"]]
    default_bucket_id = view.get("default_bucket_id")
    if default_bucket_id in bucket_ids and default_bucket_id != done_bucket_id:
        return default_bucket_id
    return next(
        (bucket_id for bucket_id in bucket_ids if bucket_id != done_bucket_id),
        parent_bucket["id"],
    )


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


# Fields Vikunja expects as strings, even when the value looks like a number.
TEXT_FIELDS = {"title", "description", "identifier", "hex_color"}


def _parse_fields(fields: list[str]) -> dict:
    parsed: dict = {}
    for field in fields:
        if "=" not in field:
            _die(f"Bad format: {field!r} — use key=value")
        key, _, value = field.partition("=")
        if key in TEXT_FIELDS:
            parsed[key] = value
            continue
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


async def _load_projects(
    project_ids: list[int] | None = None,
    *,
    hydrate_tasks: bool = False,
    raw_description: bool = False,
    include_archived: bool = False,
) -> list[Project]:
    selected_project_ids = set(project_ids) if project_ids else None
    async with api.vikunja_client() as client:
        projects = await api.get_projects_snapshot(
            client,
            project_ids=selected_project_ids,
            hydrate_tasks=hydrate_tasks,
            normalize_task_descriptions=not raw_description,
            # Projects named by ID are always included, archived or not.
            include_archived=include_archived,
        )
    return _visible_projects(_filter_projects(projects, project_ids))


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
