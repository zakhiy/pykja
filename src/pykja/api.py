import asyncio
from contextlib import asynccontextmanager
import time

import httpx

from .config import request_timeout, require_token, require_url
from .logger import get_logger
from .models import LabelInfo, Project
from .normalize import build_project, get_kanban_view_id, normalize_labels


log = get_logger("api")


@asynccontextmanager
async def vikunja_client():
    async with httpx.AsyncClient(
        headers={"Authorization": f"Bearer {require_token()}"},
        limits=httpx.Limits(max_connections=20),
        timeout=request_timeout(),
    ) as client:
        yield client


async def _request(
    client: httpx.AsyncClient,
    method: str,
    path: str,
    *,
    json: dict | None = None,
    params: dict | None = None,
):
    started_at = time.perf_counter()
    request = getattr(client, method.lower())
    request_kwargs = {}
    if json is not None:
        request_kwargs["json"] = json
    if params is not None:
        request_kwargs["params"] = params

    base = require_url()

    try:
        resp = await request(f"{base}{path}", **request_kwargs)
        resp.raise_for_status()
    except httpx.HTTPError:
        duration_ms = round((time.perf_counter() - started_at) * 1000, 2)
        status_code = resp.status_code if "resp" in locals() else None
        log.exception(
            "vikunja_request_failed",
            method=method,
            path=path,
            status_code=status_code,
            duration_ms=duration_ms,
        )
        raise

    duration_ms = round((time.perf_counter() - started_at) * 1000, 2)
    payload = {
        "method": method,
        "path": path,
        "status_code": resp.status_code,
        "duration_ms": duration_ms,
    }

    if method == "GET":
        log.debug("vikunja_request_succeeded", **payload)
    else:
        log.info("vikunja_request_succeeded", **payload)

    if not resp.content or not resp.content.strip():
        return {}

    return resp.json()


async def _get(client: httpx.AsyncClient, path: str):
    return await _request(client, "GET", path)


async def get_projects(client: httpx.AsyncClient, include_archived: bool = True) -> list[dict]:
    data = await _get(client, "/projects")
    projects = data if isinstance(data, list) else []
    if not include_archived:
        return projects

    archived_data = await _request(client, "GET", "/projects", params={"is_archived": "true"})
    archived_projects = archived_data if isinstance(archived_data, list) else []
    merged: dict[int, dict] = {}
    for project in [*projects, *archived_projects]:
        if isinstance(project, dict) and isinstance(project.get("id"), int):
            merged[project["id"]] = project
    return list(merged.values())


async def get_project(client: httpx.AsyncClient, project_id: int) -> dict:
    data = await _get(client, f"/projects/{project_id}")
    return data if isinstance(data, dict) else {}


async def get_labels(client: httpx.AsyncClient) -> list[dict]:
    labels: list[dict] = []
    page = 1
    while True:
        data = await _request(client, "GET", "/labels", params={"page": page, "per_page": 100})
        batch = data if isinstance(data, list) else []
        if not batch:
            break
        labels.extend(batch)
        page += 1
        if page > 100:
            break
    return labels


async def create_label(client: httpx.AsyncClient, **fields) -> dict:
    return await _request(client, "PUT", "/labels", json=fields)


async def set_label_color(client: httpx.AsyncClient, label_id: int, color: str) -> dict:
    path = f"/labels/{label_id}"
    label = await _get(client, path)
    # Vikunja replaces all editable label fields on update.
    return await _request(
        client,
        "POST",
        path,
        json={
            "title": label["title"],
            "description": label["description"],
            "hex_color": color,
        },
    )


async def create_project(client: httpx.AsyncClient, **fields) -> dict:
    return await _request(client, "PUT", "/projects", json=fields)


async def delete_project(client: httpx.AsyncClient, project_id: int) -> dict:
    return await _request(client, "DELETE", f"/projects/{project_id}")


async def patch_project(client: httpx.AsyncClient, project_id: int, fields: dict) -> dict:
    return await _request(client, "POST", f"/projects/{project_id}", json=fields)


async def create_bucket(
    client: httpx.AsyncClient,
    *,
    project_id: int,
    view_id: int,
    **fields,
) -> dict:
    payload = {"project_view_id": view_id}
    payload.update(fields)
    return await _request(
        client,
        "PUT",
        f"/projects/{project_id}/views/{view_id}/buckets",
        json=payload,
    )


async def get_task(
    client: httpx.AsyncClient,
    task_id: int,
    *,
    expand: list[str] | None = None,
) -> dict:
    params = None
    if expand:
        params = {"expand": expand}
    data = await _request(client, "GET", f"/tasks/{task_id}", params=params)
    return data if isinstance(data, dict) else {}


async def get_view_tasks_raw(
    client: httpx.AsyncClient,
    project_id: int,
    view_id: int,
) -> list[dict]:
    data = await _get(client, f"/projects/{project_id}/views/{view_id}/tasks")
    return data if isinstance(data, list) else []


async def patch_task(client: httpx.AsyncClient, task_id: int, fields: dict) -> dict:
    return await _request(client, "POST", f"/tasks/{task_id}", json=fields)


async def delete_task(client: httpx.AsyncClient, task_id: int) -> dict:
    return await _request(client, "DELETE", f"/tasks/{task_id}")


async def create_task_relation(
    client: httpx.AsyncClient,
    *,
    task_id: int,
    other_task_id: int,
    relation_kind: str,
) -> dict:
    return await _request(
        client,
        "PUT",
        f"/tasks/{task_id}/relations",
        json={
            "task_id": task_id,
            "other_task_id": other_task_id,
            "relation_kind": relation_kind,
        },
    )


async def delete_task_relation(
    client: httpx.AsyncClient,
    *,
    task_id: int,
    other_task_id: int,
    relation_kind: str,
) -> dict:
    return await _request(
        client,
        "DELETE",
        f"/tasks/{task_id}/relations/{relation_kind}/{other_task_id}",
    )


async def add_label(client: httpx.AsyncClient, task_id: int, label_id: int) -> None:
    await _request(
        client, "PUT", f"/tasks/{task_id}/labels", json={"label_id": label_id}
    )


async def remove_label(client: httpx.AsyncClient, task_id: int, label_id: int) -> None:
    await _request(client, "DELETE", f"/tasks/{task_id}/labels/{label_id}")


async def create_task(
    client: httpx.AsyncClient,
    project_id: int,
    title: str,
    bucket_id: int | None = None,
    **kwargs,
) -> dict:
    payload: dict = {"project_id": project_id, "title": title}
    if bucket_id is not None:
        payload["bucket_id"] = bucket_id
    payload.update(kwargs)
    return await _request(client, "PUT", f"/projects/{project_id}/tasks", json=payload)


async def move_task_to_bucket(
    client: httpx.AsyncClient,
    *,
    project_id: int,
    view_id: int,
    bucket_id: int,
    task_id: int,
) -> dict:
    return await _request(
        client,
        "POST",
        f"/projects/{project_id}/views/{view_id}/buckets/{bucket_id}/tasks",
        json={
            "bucket_id": bucket_id,
            "project_view_id": view_id,
            "task_id": task_id,
        },
    )


async def update_task_position(
    client: httpx.AsyncClient,
    *,
    task_id: int,
    view_id: int,
    position: float,
) -> dict:
    return await _request(
        client,
        "POST",
        f"/tasks/{task_id}/position",
        json={
            "project_view_id": view_id,
            "task_id": task_id,
            "position": position,
        },
    )


async def get_projects_snapshot(
    client: httpx.AsyncClient,
    project_ids: set[int] | None = None,
    hydrate_tasks: bool = False,
    normalize_task_descriptions: bool = True,
) -> list[Project]:
    project_views = await get_project_views(
        client,
        project_ids=project_ids,
        hydrate_tasks=hydrate_tasks,
        normalize_task_descriptions=normalize_task_descriptions,
    )
    return [project for project, _view_id in project_views]


async def get_project_views(
    client: httpx.AsyncClient,
    project_ids: set[int] | None = None,
    hydrate_tasks: bool = False,
    normalize_task_descriptions: bool = True,
) -> list[tuple[Project, int]]:
    project_views = await get_project_views_raw(client, project_ids=project_ids)

    projects: list[tuple[Project, int]] = []
    for raw_project, view_id, raw_buckets in project_views:
        buckets = raw_buckets
        if hydrate_tasks:
            buckets = await _hydrate_bucket_tasks(client, raw_buckets)
        projects.append(
            (
                build_project(
                    raw_project,
                    buckets,
                    normalize_task_descriptions=normalize_task_descriptions,
                ),
                view_id,
            )
        )

    return projects


async def _hydrate_bucket_tasks(
    client: httpx.AsyncClient, raw_buckets: list[dict]
) -> list[dict]:
    task_ids: list[int] = []
    for raw_bucket in raw_buckets:
        for raw_task in raw_bucket.get("tasks") or []:
            if isinstance(raw_task, dict) and isinstance(raw_task.get("id"), int):
                task_ids.append(raw_task["id"])

    if not task_ids:
        return raw_buckets

    hydrated_tasks = await asyncio.gather(
        *[get_task(client, task_id) for task_id in task_ids],
        return_exceptions=True,
    )
    hydrated_by_id = {
        task["id"]: task
        for task in hydrated_tasks
        if isinstance(task, dict) and isinstance(task.get("id"), int)
    }
    failed_task_ids: set[int] = set()
    for task_id, task in zip(task_ids, hydrated_tasks):
        if isinstance(task, Exception):
            failed_task_ids.add(task_id)
            log.warning("task_hydration_skipped", task_id=task_id, error=str(task))

    return [
        {
            **raw_bucket,
            "tasks": [
                hydrated_by_id.get(raw_task["id"], raw_task)
                for raw_task in raw_bucket.get("tasks") or []
                if isinstance(raw_task, dict) and isinstance(raw_task.get("id"), int)
                and raw_task["id"] not in failed_task_ids
            ],
        }
        for raw_bucket in raw_buckets
        if isinstance(raw_bucket, dict)
    ]


async def get_project_views_raw(
    client: httpx.AsyncClient,
    project_ids: set[int] | None = None,
) -> list[tuple[dict, int, list[dict]]]:
    if project_ids is None:
        raw_projects = await get_projects(client)
    else:
        raw_projects = await asyncio.gather(
            *[get_project(client, project_id) for project_id in project_ids],
            return_exceptions=True,
        )
    log.debug("projects_snapshot_fetched", raw_project_count=len(raw_projects))

    selected_projects: list[tuple[dict, int]] = []
    for raw_project in raw_projects:
        if isinstance(raw_project, Exception):
            log.warning("project_skipped", error=str(raw_project))
            continue
        if not (
            isinstance(raw_project, dict)
            and isinstance(raw_project.get("id"), int)
            and raw_project["id"] > 0
        ):
            continue

        view_id = get_kanban_view_id(raw_project)
        if view_id is None:
            continue

        if project_ids is not None and raw_project["id"] not in project_ids:
            continue

        selected_projects.append((raw_project, view_id))

    bucket_payloads = await asyncio.gather(
        *[
            get_view_tasks_raw(client, raw_project["id"], view_id)
            for raw_project, view_id in selected_projects
        ],
        return_exceptions=True,
    )

    project_views: list[tuple[dict, int, list[dict]]] = []
    for (raw_project, view_id), raw_buckets in zip(selected_projects, bucket_payloads):
        if isinstance(raw_buckets, Exception):
            log.warning(
                "project_view_tasks_skipped",
                project_id=raw_project["id"],
                view_id=view_id,
                error=str(raw_buckets),
            )
            continue
        project_views.append((raw_project, view_id, raw_buckets))
    return project_views


async def get_label_map(client: httpx.AsyncClient) -> dict[str, LabelInfo]:
    return normalize_labels(await get_labels(client))
