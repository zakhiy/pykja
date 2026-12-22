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


def _fake_vikunja(monkeypatch, handler, *, set_url: bool = True):
    """Route the CLI's Vikunja client through an in-process HTTP handler."""
    from contextlib import asynccontextmanager

    if set_url:
        monkeypatch.setenv("VIKUNJA_URL", "http://test.local/api/v1")

    @asynccontextmanager
    async def fake_client():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            yield client

    monkeypatch.setattr(api, "vikunja_client", fake_client)


def _status_handler(request: httpx.Request) -> httpx.Response:
    if request.url.path == "/api/v1/info":
        return httpx.Response(200, json={"version": "v2.7.1"})
    if request.url.path == "/api/v1/user":
        return httpx.Response(200, json={"id": 1, "username": "alice", "name": "Alice"})
    return httpx.Response(404, json={"code": 404, "message": "Not found"})


def test_status_reports_server_and_user(monkeypatch):
    _fake_vikunja(monkeypatch, _status_handler)

    result = CliRunner().invoke(cli.app, ["status"])

    assert result.exit_code == 0
    assert "http://test.local/api/v1" in result.stdout
    assert "alice" in result.stdout
    assert "v2.7.1" in result.stdout


def test_status_json_output(monkeypatch):
    from pykja.configfile import config_path, write_settings

    write_settings({"VIKUNJA_TOKEN": "tk_file"})
    _fake_vikunja(monkeypatch, _status_handler)

    result = CliRunner().invoke(cli.app, ["status", "--json"])

    assert result.exit_code == 0
    assert json.loads(result.stdout) == {
        "url": "http://test.local/api/v1",
        "version": "v2.7.1",
        "username": "alice",
        "url_source": "environment",
        "token_source": str(config_path()),
    }


def test_status_reports_sources(monkeypatch):
    from pykja.configfile import write_settings

    write_settings({"VIKUNJA_TOKEN": "tk_file"})
    _fake_vikunja(monkeypatch, _status_handler)

    result = CliRunner().invoke(cli.app, ["status"])

    assert result.exit_code == 0
    assert "URL from environment, token from" in result.stdout
    assert "pykja/env" in result.stdout


def test_status_reports_single_source_when_both_match(monkeypatch):
    from pykja.configfile import write_settings

    write_settings({"VIKUNJA_URL": "http://test.local/api/v1", "VIKUNJA_TOKEN": "tk_file"})
    _fake_vikunja(monkeypatch, _status_handler, set_url=False)

    result = CliRunner().invoke(cli.app, ["status"])

    assert result.exit_code == 0
    assert "URL and token from" in result.stdout


def test_status_fails_when_token_is_rejected(monkeypatch):
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/v1/info":
            return httpx.Response(200, json={"version": "v2.7.1"})
        return httpx.Response(
            401,
            json={
                "code": 11,
                "message": "missing, malformed, expired or otherwise invalid token provided",
            },
        )

    _fake_vikunja(monkeypatch, handler)

    result = CliRunner().invoke(cli.app, ["status"])

    assert result.exit_code == 1
    assert result.stdout == ""
    assert "VIKUNJA_TOKEN" in result.stderr


def test_http_error_message_points_at_token_on_401():
    request = httpx.Request("GET", "http://test.local/api/v1/projects")
    response = httpx.Response(
        401,
        json={
            "code": 11,
            "message": "missing, malformed, expired or otherwise invalid token provided",
        },
        request=request,
    )
    error = httpx.HTTPStatusError("401", request=request, response=response)

    message = _http_error_message(error)

    assert message == (
        "missing, malformed, expired or otherwise invalid token provided. "
        "Check VIKUNJA_TOKEN: the token may have expired or been revoked."
    )


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("vikunja.example.com", "https://vikunja.example.com/api/v1"),
        ("https://v.example.com/", "https://v.example.com/api/v1"),
        ("http://localhost:3456/api/v1/", "http://localhost:3456/api/v1"),
        ("  https://v.example.com/api/v1  ", "https://v.example.com/api/v1"),
    ],
)
def test_normalize_url(raw, expected):
    from pykja.cli.config import normalize_url

    assert normalize_url(raw) == expected


def test_config_saves_url_and_token(monkeypatch):
    from pykja.configfile import read_config

    _fake_vikunja(monkeypatch, _status_handler, set_url=False)

    result = CliRunner().invoke(cli.app, ["config"], input="http://test.local\ntk_new\n")

    assert result.exit_code == 0, result.output
    assert read_config() == {
        "VIKUNJA_URL": "http://test.local/api/v1",
        "VIKUNJA_TOKEN": "tk_new",
    }
    after_prompts = result.output.split("✓ Saved", 1)[1]
    assert "tk_new" not in after_prompts
    assert "alice" in after_prompts


def test_config_hides_token_on_a_terminal(monkeypatch):
    from pykja.cli import config as config_cli

    _fake_vikunja(monkeypatch, _status_handler, set_url=False)
    monkeypatch.setattr(config_cli, "_hide_token_input", lambda: True)

    result = CliRunner().invoke(cli.app, ["config"], input="http://test.local\ntk_new\n")

    assert result.exit_code == 0, result.output
    assert "tk_new" not in result.output


def test_config_empty_token_keeps_current(monkeypatch):
    from pykja.configfile import read_config, write_settings

    write_settings({"VIKUNJA_URL": "http://test.local/api/v1", "VIKUNJA_TOKEN": "tk_old"})
    _fake_vikunja(monkeypatch, _status_handler, set_url=False)

    result = CliRunner().invoke(cli.app, ["config"], input="\n\n")

    assert result.exit_code == 0, result.output
    assert read_config()["VIKUNJA_TOKEN"] == "tk_old"
    assert "tk_old" not in result.output


def test_config_reprompts_for_empty_token_when_none_saved(monkeypatch):
    from pykja.configfile import read_config

    _fake_vikunja(monkeypatch, _status_handler, set_url=False)

    result = CliRunner().invoke(cli.app, ["config"], input="http://test.local\n\ntk_new\n")

    assert result.exit_code == 0, result.output
    assert read_config()["VIKUNJA_TOKEN"] == "tk_new"


def test_config_does_not_save_when_check_fails(monkeypatch):
    from pykja.configfile import config_path

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/v1/info":
            return httpx.Response(200, json={"version": "v2.7.1"})
        return httpx.Response(401, json={"code": 11, "message": "invalid token provided"})

    _fake_vikunja(monkeypatch, handler, set_url=False)

    result = CliRunner().invoke(cli.app, ["config"], input="http://test.local\ntk_bad\n")

    assert result.exit_code == 1
    assert not config_path().exists()
    assert "VIKUNJA_TOKEN" in result.stderr


def test_config_restores_environment_after_check(monkeypatch):
    import os

    _fake_vikunja(monkeypatch, _status_handler, set_url=False)

    CliRunner().invoke(cli.app, ["config"], input="http://test.local\ntk_new\n")

    assert "VIKUNJA_URL" not in os.environ
    assert "VIKUNJA_TOKEN" not in os.environ


def test_config_warns_when_environment_overrides(monkeypatch):
    from pykja.configfile import read_config

    _fake_vikunja(monkeypatch, _status_handler)
    monkeypatch.setenv("VIKUNJA_TOKEN", "tk_env")

    result = CliRunner().invoke(cli.app, ["config"], input="http://test.local\ntk_new\n")

    assert result.exit_code == 0, result.output
    assert read_config()["VIKUNJA_TOKEN"] == "tk_new"
    assert "VIKUNJA_TOKEN" in result.stderr
    assert "environment" in result.stderr
    assert "VIKUNJA_URL" not in result.stderr


def test_config_and_status_print_long_paths_unbroken(monkeypatch, tmp_path):
    from pykja.configfile import config_path

    # Longer than the 80-column test terminal on any OS.
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / ("x" * 80)))
    _fake_vikunja(monkeypatch, _status_handler, set_url=False)
    configured = CliRunner().invoke(cli.app, ["config"], input="http://test.local\ntk_new\n")
    status = CliRunner().invoke(cli.app, ["status"])

    assert len(str(config_path())) > 80
    assert str(config_path()) in configured.stdout
    assert str(config_path()) in status.stdout


def test_config_reports_unwritable_file_without_traceback(monkeypatch):
    from pykja.configfile import config_path

    config_path().mkdir(parents=True)
    _fake_vikunja(monkeypatch, _status_handler, set_url=False)

    result = CliRunner().invoke(cli.app, ["config"], input="http://test.local\ntk_new\n")

    assert result.exit_code == 1
    assert "Could not" in result.stderr
    assert "Traceback" not in result.output


def test_config_ignores_empty_environment_value(monkeypatch):
    _fake_vikunja(monkeypatch, _status_handler, set_url=False)
    monkeypatch.setenv("VIKUNJA_TOKEN", "")

    result = CliRunner().invoke(cli.app, ["config"], input="http://test.local\ntk_new\n")

    assert result.exit_code == 0, result.output
    assert "Warning" not in result.stderr


def test_config_does_not_save_when_server_is_unreachable(monkeypatch):
    from pykja.configfile import config_path

    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused", request=request)

    _fake_vikunja(monkeypatch, handler, set_url=False)

    result = CliRunner().invoke(cli.app, ["config"], input="http://test.local\ntk_new\n")

    assert result.exit_code == 1
    assert "Could not reach Vikunja" in result.stderr
    assert not config_path().exists()


def test_config_warns_when_environment_overrides_url(monkeypatch):
    _fake_vikunja(monkeypatch, _status_handler, set_url=False)
    monkeypatch.setenv("VIKUNJA_URL", "http://other.local/api/v1")

    result = CliRunner().invoke(cli.app, ["config"], input="http://test.local\ntk_new\n")

    assert result.exit_code == 0, result.output
    assert "VIKUNJA_URL is also set in your environment" in result.stderr


def test_status_describes_missing_source_as_unset():
    from pykja.cli.status import _sources_line

    assert _sources_line(None, None) == "URL and token from unknown source"


def _command_paths(command, path=()):
    yield path
    for name, sub in getattr(command, "commands", {}).items():
        yield from _command_paths(sub, (*path, name))


def test_help_is_plain_text_for_every_command():
    import typer.main

    root = typer.main.get_command(cli.app)
    paths = list(_command_paths(root))
    assert ("task", "subtask", "ls") in paths

    for path in paths:
        result = CliRunner().invoke(cli.app, [*path, "--help"])
        assert result.exit_code == 0, path
        assert result.stdout.startswith("Usage: pykja"), path
        assert "╭" not in result.stdout, path


def test_usage_errors_are_plain_text():
    result = CliRunner().invoke(cli.app, ["nope"])

    assert result.exit_code == 2
    assert "No such command" in result.stderr
    assert "╭" not in result.stderr


def _help_section(text: str, title: str) -> list[str]:
    section = text.split(f"{title}:\n", 1)[1].split("\n\n", 1)[0]
    return [line.split()[0] for line in section.splitlines() if line.startswith("  ") and line.strip()]


def test_root_help_lists_everyday_commands_first():
    result = CliRunner().invoke(cli.app, ["--help"])

    assert _help_section(result.stdout, "Commands") == [
        "task",
        "project",
        "label",
        "status",
        "config",
    ]


def test_root_help_hides_completion_options():
    result = CliRunner().invoke(cli.app, ["--help"])

    assert _help_section(result.stdout, "Options") == ["--version", "--help"]


def test_completion_options_still_work(monkeypatch):
    # Typer's switch for naming the shell instead of detecting it from parent processes.
    monkeypatch.setenv("_TYPER_COMPLETE_TEST_DISABLE_SHELL_DETECTION", "1")

    result = CliRunner().invoke(cli.app, ["--show-completion", "zsh"])

    assert result.exit_code == 0
    assert "compdef" in result.stdout
