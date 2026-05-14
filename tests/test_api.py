import asyncio
from collections import Counter

import httpx

from pykja.api import _request, get_project_views


def test_request_returns_empty_dict_for_empty_success_body():
    async def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(204, content=b"")

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    try:
        result = asyncio.run(_request(client, "DELETE", "/tasks/1"))
    finally:
        asyncio.run(client.aclose())

    assert result == {}


def test_get_project_views_hydrates_tasks_with_full_metadata(monkeypatch):
    monkeypatch.setenv("VIKUNJA_URL", "http://test.local/api/v1")
    monkeypatch.setenv("VIKUNJA_TOKEN", "test-token")

    async def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/v1/projects":
            return httpx.Response(
                200,
                json=[
                    {
                        "id": 1,
                        "title": "Project",
                        "views": [{"id": 10, "view_kind": "kanban"}],
                    }
                ],
            )

        if request.url.path == "/api/v1/projects/1/views/10/tasks":
            return httpx.Response(
                200,
                json=[
                    {
                        "id": 11,
                        "title": "Todo",
                        "tasks": [{"id": 101, "title": "Stale title", "labels": []}],
                    }
                ],
            )

        if request.url.path == "/api/v1/projects/1/tasks":
            return httpx.Response(
                200,
                json=[{"id": 101, "title": "Fresh title", "done": False}],
            )

        if request.url.path == "/api/v1/tasks/101":
            return httpx.Response(
                200,
                json={
                    "id": 101,
                    "title": "Fresh title",
                    "description": "Fresh description",
                    "labels": [{"id": 1, "title": "bug"}],
                    "due_date": "2026-05-01T12:00:00Z",
                    "created": "2026-05-01T10:00:00Z",
                    "updated": "2026-05-01T11:00:00Z",
                    "identifier": "TASK-101",
                    "done": False,
                    "priority": 0,
                },
            )

        raise AssertionError(f"Unexpected request: {request.method} {request.url}")

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    try:
        project_views = asyncio.run(get_project_views(client, hydrate_tasks=True))
    finally:
        asyncio.run(client.aclose())

    project, view_id = project_views[0]
    task = project["buckets"][0]["tasks"][0]

    assert view_id == 10
    assert task["title"] == "Fresh title"
    assert task["description"] == "Fresh description"
    assert task["labels"] == ["bug"]
    assert task["due_date"] == "2026-05-01T12:00:00Z"
    assert task["created"] == "2026-05-01T10:00:00Z"
    assert task["updated"] == "2026-05-01T11:00:00Z"


def test_get_project_views_skips_task_hydration_by_default(monkeypatch):
    monkeypatch.setenv("VIKUNJA_URL", "http://test.local/api/v1")
    monkeypatch.setenv("VIKUNJA_TOKEN", "test-token")
    requests = Counter()

    async def handler(request: httpx.Request) -> httpx.Response:
        requests[request.url.path] += 1

        if request.url.path == "/api/v1/projects":
            return httpx.Response(
                200,
                json=[
                    {
                        "id": 1,
                        "title": "Project",
                        "views": [{"id": 10, "view_kind": "kanban"}],
                    }
                ],
            )

        if request.url.path == "/api/v1/projects/1/views/10/tasks":
            return httpx.Response(
                200,
                json=[
                    {
                        "id": 11,
                        "title": "Todo",
                        "tasks": [{"id": 101, "title": "Stale title", "labels": []}],
                    }
                ],
            )

        if request.url.path == "/api/v1/projects/1/tasks":
            return httpx.Response(
                200,
                json=[{"id": 101, "title": "Stale title", "done": False}],
            )

        raise AssertionError(f"Unexpected request: {request.method} {request.url}")

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    try:
        project_views = asyncio.run(get_project_views(client))
    finally:
        asyncio.run(client.aclose())

    project, view_id = project_views[0]
    task = project["buckets"][0]["tasks"][0]

    assert view_id == 10
    assert task["title"] == "Stale title"
    assert requests["/api/v1/tasks/101"] == 0


def test_get_project_views_can_preserve_raw_descriptions_without_hydration(monkeypatch):
    monkeypatch.setenv("VIKUNJA_URL", "http://test.local/api/v1")
    monkeypatch.setenv("VIKUNJA_TOKEN", "test-token")
    requests = Counter()

    async def handler(request: httpx.Request) -> httpx.Response:
        requests[request.url.path] += 1

        if request.url.path == "/api/v1/projects":
            return httpx.Response(
                200,
                json=[
                    {
                        "id": 1,
                        "title": "Project",
                        "views": [{"id": 10, "view_kind": "kanban"}],
                    }
                ],
            )

        if request.url.path == "/api/v1/projects/1/views/10/tasks":
            return httpx.Response(
                200,
                json=[
                    {
                        "id": 11,
                        "title": "Todo",
                        "tasks": [
                            {
                                "id": 101,
                                "title": "Task",
                                "description": "<p>Raw <strong>HTML</strong></p>",
                                "labels": [],
                            }
                        ],
                    }
                ],
            )

        if request.url.path == "/api/v1/projects/1/tasks":
            return httpx.Response(
                200,
                json=[{"id": 101, "title": "Task", "done": False}],
            )

        raise AssertionError(f"Unexpected request: {request.method} {request.url}")

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    try:
        project_views = asyncio.run(
            get_project_views(client, normalize_task_descriptions=False)
        )
    finally:
        asyncio.run(client.aclose())

    project, _view_id = project_views[0]
    task = project["buckets"][0]["tasks"][0]

    assert task["description"] == "<p>Raw <strong>HTML</strong></p>"
    assert requests["/api/v1/tasks/101"] == 0
