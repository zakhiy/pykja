import asyncio
from collections import Counter

import httpx
import pytest

from pykja.api import (
    VikunjaResponseError,
    _request,
    get_labels,
    get_project_views,
    get_projects,
    get_view_tasks_raw,
)


def test_request_returns_empty_dict_for_empty_success_body(monkeypatch):
    monkeypatch.setenv("VIKUNJA_URL", "http://test.local/api/v1")
    monkeypatch.setenv("VIKUNJA_TOKEN", "test-token")

    async def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(204, content=b"")

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    try:
        result = asyncio.run(_request(client, "DELETE", "/tasks/1"))
    finally:
        asyncio.run(client.aclose())

    assert result == {}


def test_get_projects_merges_archived_projects(monkeypatch):
    monkeypatch.setenv("VIKUNJA_URL", "http://test.local/api/v1")
    monkeypatch.setenv("VIKUNJA_TOKEN", "test-token")

    async def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path != "/api/v1/projects":
            raise AssertionError(f"Unexpected request: {request.method} {request.url}")
        if request.url.params.get("is_archived") == "true":
            return httpx.Response(200, json=[{"id": 2, "title": "Old", "is_archived": True}])
        return httpx.Response(200, json=[{"id": 1, "title": "Current", "is_archived": False}])

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    try:
        projects = asyncio.run(get_projects(client))
    finally:
        asyncio.run(client.aclose())

    assert {project["id"] for project in projects} == {1, 2}


def test_get_labels_fetches_all_pages(monkeypatch):
    monkeypatch.setenv("VIKUNJA_URL", "http://test.local/api/v1")
    monkeypatch.setenv("VIKUNJA_TOKEN", "test-token")
    pages: list[str] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path != "/api/v1/labels":
            raise AssertionError(f"Unexpected request: {request.method} {request.url}")
        page = request.url.params.get("page")
        pages.append(page)
        if page == "1":
            return httpx.Response(200, json=[{"id": i, "title": f"label-{i}"} for i in range(100)])
        if page == "2":
            return httpx.Response(200, json=[{"id": 101, "title": "career"}])
        return httpx.Response(200, json=[])

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    try:
        labels = asyncio.run(get_labels(client))
    finally:
        asyncio.run(client.aclose())

    assert pages == ["1", "2", "3"]
    assert labels[-1]["title"] == "career"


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


def test_get_project_views_skips_tasks_that_fail_hydration(monkeypatch):
    monkeypatch.setenv("VIKUNJA_URL", "http://test.local/api/v1")
    monkeypatch.setenv("VIKUNJA_TOKEN", "test-token")

    async def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/v1/projects":
            return httpx.Response(200, json=[{"id": 1, "title": "Project", "views": [{"id": 10, "view_kind": "kanban"}]}])
        if request.url.path == "/api/v1/projects/1/views/10/tasks":
            return httpx.Response(200, json=[{"id": 11, "title": "Todo", "tasks": [{"id": 101, "title": "Good", "labels": []}, {"id": 102, "title": "Bad", "labels": []}]}])
        if request.url.path == "/api/v1/tasks/101":
            return httpx.Response(200, json={"id": 101, "title": "Good", "done": False, "labels": []})
        if request.url.path == "/api/v1/tasks/102":
            return httpx.Response(504, json={"message": "timeout"})
        raise AssertionError(f"Unexpected request: {request.method} {request.url}")

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    try:
        project_views = asyncio.run(get_project_views(client, hydrate_tasks=True))
    finally:
        asyncio.run(client.aclose())

    project, _view_id = project_views[0]
    assert [task["id"] for task in project["buckets"][0]["tasks"]] == [101]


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


def test_get_project_views_skips_projects_with_failing_task_views(monkeypatch):
    monkeypatch.setenv("VIKUNJA_URL", "http://test.local/api/v1")
    monkeypatch.setenv("VIKUNJA_TOKEN", "test-token")

    async def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/v1/projects":
            return httpx.Response(
                200,
                json=[
                    {"id": 1, "title": "Good", "views": [{"id": 10, "view_kind": "kanban"}]},
                    {"id": 2, "title": "Bad", "views": [{"id": 20, "view_kind": "kanban"}]},
                ],
            )
        if request.url.path == "/api/v1/projects/1/views/10/tasks":
            return httpx.Response(200, json=[])
        if request.url.path == "/api/v1/projects/2/views/20/tasks":
            return httpx.Response(504, json={"message": "timeout"})
        raise AssertionError(f"Unexpected request: {request.method} {request.url}")

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    try:
        project_views = asyncio.run(get_project_views(client))
    finally:
        asyncio.run(client.aclose())

    assert [project["title"] for project, _view_id in project_views] == ["Good"]


def _fake_env(monkeypatch):
    monkeypatch.setenv("VIKUNJA_URL", "http://test.local/api/v1")
    monkeypatch.setenv("VIKUNJA_TOKEN", "test-token")


def _call(handler, coro_factory):
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    try:
        return asyncio.run(coro_factory(client))
    finally:
        asyncio.run(client.aclose())


def test_get_projects_follows_pagination_header(monkeypatch):
    _fake_env(monkeypatch)
    pages: list[str] = []
    pseudo = {"id": -2, "title": "My Open Tasks"}

    async def handler(request: httpx.Request) -> httpx.Response:
        page = request.url.params["page"]
        pages.append(page)
        headers = {"x-pagination-total-pages": "2"}
        if page == "1":
            return httpx.Response(200, json=[{"id": 1}, {"id": 2}, pseudo], headers=headers)
        if page == "2":
            return httpx.Response(200, json=[{"id": 3}, pseudo], headers=headers)
        # Vikunja keeps returning the pseudo project past the last page.
        return httpx.Response(200, json=[pseudo], headers={"x-pagination-total-pages": "0"})

    projects = _call(handler, lambda client: get_projects(client, include_archived=False))

    assert pages == ["1", "2"]
    assert [project["id"] for project in projects] == [1, 2, -2, 3]


def test_pagination_without_header_stops_when_nothing_new(monkeypatch):
    _fake_env(monkeypatch)
    pages: list[str] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        pages.append(request.url.params["page"])
        return httpx.Response(200, json=[{"id": 1}, {"id": -2}])

    projects = _call(handler, lambda client: get_projects(client, include_archived=False))

    assert pages == ["1", "2"]
    assert [project["id"] for project in projects] == [1, -2]


def test_get_view_tasks_raw_fetches_remaining_bucket_pages(monkeypatch):
    _fake_env(monkeypatch)
    requests: list[dict] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        params = dict(request.url.params)
        requests.append(params)
        if "filter" not in params:
            return httpx.Response(
                200,
                json=[
                    {"id": 10, "title": "Big", "count": 5, "tasks": [{"id": 1}, {"id": 2}]},
                    {"id": 11, "title": "Small", "count": 1, "tasks": [{"id": 9}]},
                ],
            )
        assert params["filter"] == "bucket_id = 10"
        page = params["page"]
        if page == "2":
            return httpx.Response(200, json=[{"id": 3}, {"id": 4}])
        if page == "3":
            return httpx.Response(200, json=[{"id": 5}])
        return httpx.Response(200, json=[])

    buckets = _call(handler, lambda client: get_view_tasks_raw(client, 1, 2))

    assert [task["id"] for task in buckets[0]["tasks"]] == [1, 2, 3, 4, 5]
    assert [task["id"] for task in buckets[1]["tasks"]] == [9]
    assert [r.get("page") for r in requests if "filter" in r] == ["2", "3"]


def test_non_json_response_raises_clear_error(monkeypatch):
    monkeypatch.setenv("VIKUNJA_URL", "http://test.local")
    monkeypatch.setenv("VIKUNJA_TOKEN", "test-token")

    async def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text="<!doctype html><html></html>")

    with pytest.raises(VikunjaResponseError, match="/api/v1"):
        _call(handler, lambda client: _request(client, "GET", "/projects"))
