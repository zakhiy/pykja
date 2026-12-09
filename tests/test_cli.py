import asyncio
import json

import httpx
import pytest
from typer.testing import CliRunner

import pykja.cli as cli
from pykja import api
from pykja.cli import project as project_cli
from pykja.cli import task as task_cli
from pykja.cli._shared import _emit_mutation_result, _http_error_message
from pykja.cli._tasks import _parse_fields, _patch_task_fields


def test_emit_mutation_result_defaults_to_json(capsys):
    _emit_mutation_result({"id": 1, "created": True}, "created", formatted=False)

    captured = capsys.readouterr()
    assert json.loads(captured.out) == {"id": 1, "created": True}


def test_emit_mutation_result_can_output_formatted_status(capsys):
    _emit_mutation_result({"id": 1}, "created", formatted=True)

    captured = capsys.readouterr()
    assert captured.out.strip() == "created"


@pytest.mark.parametrize("color", ["red", "12345", "1234567", "gg0000"])
def test_label_color_rejects_invalid_hex_before_connecting(monkeypatch, color):
    def unexpected_client():
        pytest.fail("Invalid colors must not connect to Vikunja")

    monkeypatch.setattr(api, "vikunja_client", unexpected_client)
    result = CliRunner().invoke(cli.app, ["label", "color", "12", color])

    assert result.exit_code == 2
    assert "Expected a six-digit hex color" in result.stderr


def test_project_ls_defaults_to_formatted_active_projects(monkeypatch):
    captured: dict = {}
    projects = [{"id": 1, "title": "Current"}]

    async def fake_load_project_catalog(project_ids=None, *, include_archived=False):
        captured["project_ids"] = project_ids
        captured["include_archived"] = include_archived
        return projects

    monkeypatch.setattr(project_cli, "_load_project_catalog", fake_load_project_catalog)
    monkeypatch.setattr(
        project_cli, "render_projects", lambda value: captured.update(rendered=value)
    )

    project_cli.project_ls()

    assert captured == {
        "project_ids": None,
        "include_archived": False,
        "rendered": projects,
    }


def test_project_ls_json_can_include_archived_projects(monkeypatch, capsys):
    captured: dict = {}
    projects = [{"id": 2, "title": "Old", "is_archived": True}]

    async def fake_load_project_catalog(project_ids=None, *, include_archived=False):
        captured["include_archived"] = include_archived
        return projects

    monkeypatch.setattr(project_cli, "_load_project_catalog", fake_load_project_catalog)

    project_cli.project_ls(archived=True, json_output=True)

    assert captured["include_archived"] is True
    assert json.loads(capsys.readouterr().out) == projects


def test_patch_task_fields_uses_view_task_payload_for_done_updates(monkeypatch):
    monkeypatch.setenv("VIKUNJA_URL", "http://test.local/api/v1")
    monkeypatch.setenv("VIKUNJA_TOKEN", "test-token")

    captured: dict = {}

    async def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/v1/tasks/101" and request.method == "GET":
            return httpx.Response(
                200,
                json={
                    "id": 101,
                    "title": "Habit",
                    "description": "",
                    "due_date": "0001-01-01T00:00:00Z",
                    "bucket_id": 0,
                    "project_id": 1,
                    "done": False,
                    "priority": 0,
                    "labels": [],
                },
            )

        if request.url.path == "/api/v1/projects/1":
            return httpx.Response(
                200,
                json={
                    "id": 1,
                    "title": "Project",
                    "views": [{"id": 10, "view_kind": "kanban"}],
                },
            )

        if request.url.path == "/api/v1/projects/1/views/10/tasks":
            return httpx.Response(
                200,
                json=[
                    {
                        "id": 11,
                        "title": "To Do",
                        "tasks": [
                            {
                                "id": 101,
                                "title": "Habit",
                                "description": "Original description",
                                "due_date": "2026-05-03T12:00:00Z",
                                "done": False,
                                "priority": 0,
                                "labels": [],
                            }
                        ],
                    }
                ],
            )

        if request.url.path == "/api/v1/tasks/101" and request.method == "POST":
            captured.update(json.loads(request.content.decode()))
            return httpx.Response(200, json=captured)

        raise AssertionError(f"Unexpected request: {request.method} {request.url}")

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    try:
        asyncio.run(_patch_task_fields(client, 101, {"done": True}))
    finally:
        asyncio.run(client.aclose())

    assert captured["description"] == "Original description"
    assert captured["due_date"] == "2026-05-03T12:00:00Z"
    assert captured["bucket_id"] == 11
    assert captured["project_id"] == 1
    assert captured["done"] is True


def test_task_create_no_context_skips_post_create_reads(monkeypatch, capsys):
    due_date = "2026-05-30T21:00:00Z"

    class FakeClient:
        async def __aenter__(self):
            return object()

        async def __aexit__(self, *args):
            return None

    async def fake_create_task(client, project_id, title, bucket_id=None, **payload):
        return {"id": 101, "title": title, "due_date": payload.get("due_date"), "labels": []}

    async def fail(*args, **kwargs):
        pytest.fail("no-context create should not fetch or patch after create")

    monkeypatch.setattr(api, "vikunja_client", lambda: FakeClient())
    monkeypatch.setattr(api, "create_task", fake_create_task)
    monkeypatch.setattr(api, "get_task", fail)
    monkeypatch.setattr(task_cli, "_patch_task_fields", fail)

    task_cli.task_create(1, "Task", bucket_id="12", due_date=due_date, no_context=True)

    output = json.loads(capsys.readouterr().out)
    assert output["task"]["due_date"] == due_date


def test_task_ls_filters_without_implicit_hydration(monkeypatch, capsys):
    captured: dict = {}

    async def fake_load_projects(
        project_ids=None,
        *,
        hydrate_tasks: bool = False,
        raw_description: bool = False,
        include_archived: bool = False,
    ):
        captured["project_ids"] = project_ids
        captured["hydrate_tasks"] = hydrate_tasks
        captured["raw_description"] = raw_description
        return [
            {
                "id": 1,
                "title": "Habits",
                "color": "",
                "identifier": "",
                "description": "",
                "created": "",
                "updated": "",
                "is_archived": False,
                "is_favorite": False,
                "parent_project_id": 0,
                "position": 0,
                "buckets": [
                    {
                        "id": 10,
                        "title": "To-Do",
                        "tasks": [
                            {
                                "id": 101,
                                "title": "Walk",
                                "description": "id: walk\nkind: build",
                                "labels": ["habit"],
                                "due_date": "2026-06-27T08:00:00Z",
                                "done": False,
                                "priority": "",
                            },
                            {
                                "id": 102,
                                "title": "Other",
                                "description": "",
                                "labels": ["work"],
                                "due_date": "2026-06-27T09:00:00Z",
                                "done": False,
                                "priority": "",
                            },
                        ],
                    }
                ],
            }
        ]

    monkeypatch.setattr(task_cli, "_load_projects", fake_load_projects)

    task_cli.task_ls(labels=["habit"], due_date="2026-06-27", raw_description=True)

    output = json.loads(capsys.readouterr().out)
    assert [task["id"] for task in output] == [101]
    assert captured["hydrate_tasks"] is False
    assert captured["raw_description"] is True


def test_task_ls_fresh_explicitly_hydrates(monkeypatch, capsys):
    captured: dict = {}

    async def fake_load_projects(
        project_ids=None,
        *,
        hydrate_tasks: bool = False,
        raw_description: bool = False,
        include_archived: bool = False,
    ):
        captured["hydrate_tasks"] = hydrate_tasks
        return []

    monkeypatch.setattr(task_cli, "_load_projects", fake_load_projects)

    task_cli.task_ls(labels=["habit"], fresh=True)

    assert json.loads(capsys.readouterr().out) == []
    assert captured["hydrate_tasks"] is True


def test_parse_fields_keeps_text_fields_as_strings():
    fields = _parse_fields(["title=2026", "hex_color=112233", "priority=3", "done=true"])

    assert fields == {"title": "2026", "hex_color": "112233", "priority": 3, "done": True}


def test_http_error_message_uses_vikunja_message():
    request = httpx.Request("GET", "http://test.local/api/v1/tasks/1")
    response = httpx.Response(
        404, json={"code": 4002, "message": "This task does not exist"}, request=request
    )
    error = httpx.HTTPStatusError("404", request=request, response=response)

    assert _http_error_message(error) == "This task does not exist"


def test_errors_are_written_to_stderr():
    result = CliRunner().invoke(cli.app, ["task", "patch", "1", "no-equals-sign"])

    assert result.exit_code == 1
    assert result.stdout == ""
    assert "Bad format" in result.stderr


def test_version_option_prints_package_version():
    from importlib.metadata import version

    result = CliRunner().invoke(cli.app, ["--version"])

    assert result.exit_code == 0
    assert result.stdout.strip() == f"pykja {version('pykja')}"
