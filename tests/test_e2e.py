"""
End-to-end integration tests for pykja CLI.

These tests run against a real Vikunja instance started via Docker.
The `pykja_env` fixture manages the test Vikunja lifecycle and provides
environment variables for the CLI.

Test ordering matters: tests run top-to-bottom in a single session.
"""

import json
import subprocess

import httpx
import pytest

pytestmark = pytest.mark.e2e


REQUIRED_TASK_ATTRS = {
    "id",
    "title",
    "identifier",
    "bucket_id",
    "bucket",
    "project_id",
    "project",
    "project_color",
    "priority",
    "labels",
    "done",
    "due_date",
    "percent_done",
    "related_tasks",
}

MUTATION_TASK_ATTRS = {
    "id",
    "title",
    "description",
    "done",
    "priority",
    "labels",
    "due_date",
    "related_tasks",
    "created",
    "updated",
    "project_id",
    "bucket_id",
    "bucket",
    "project",
    "project_color",
}


def _run(
    args: list[str], env: dict, check: bool = True, input: str | None = None
) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["uv", "run", "pykja", *args],
        env=env,
        capture_output=True,
        text=True,
        check=check,
        input=input,
    )


def _json_result(result: subprocess.CompletedProcess) -> dict:
    return json.loads(result.stdout)


def _assert_task_mutation(result: subprocess.CompletedProcess, mutation: str) -> dict:
    output = _json_result(result)
    assert output["ok"] is True
    assert output["mutation"] == mutation
    missing = MUTATION_TASK_ATTRS - set(output["task"].keys())
    assert not missing, f"Mutation task missing attributes: {missing}"
    return output


def _ls(env: dict, *extra_args: str) -> list[dict]:
    return json.loads(_run(["task", "ls", *extra_args], env).stdout)


def _ls_nested(env: dict) -> dict:
    return json.loads(_run(["task", "ls", "-n"], env).stdout)


def _projects(env: dict) -> list[dict]:
    return json.loads(_run(["project", "ls", "--json"], env).stdout)


def _labels(env: dict) -> list[dict]:
    return json.loads(_run(["label", "ls"], env).stdout)


def _task(env: dict, task_id: int) -> dict:
    return json.loads(_run(["task", "get", str(task_id)], env).stdout)


def _task_raw(env: dict, task_id: int) -> dict:
    return json.loads(_run(["task", "get", str(task_id), "--raw-description"], env).stdout)


def _subtasks(env: dict, task_id: int) -> list[dict]:
    return json.loads(_run(["task", "subtask", "ls", str(task_id)], env).stdout)


def _api_client(env: dict) -> httpx.Client:
    return httpx.Client(
        headers={"Authorization": f"Bearer {env['VIKUNJA_TOKEN']}"},
        timeout=10.0,
    )


def _api_create_task(env: dict, title: str) -> int:
    with _api_client(env) as client:
        response = client.put(
            f"{env['VIKUNJA_URL']}/projects/{env['TEST_PROJECT_ID']}/tasks",
            json={"title": title, "bucket_id": int(env["TEST_BUCKET_TODO"])},
        )
        response.raise_for_status()
        return response.json()["id"]


def _api_label_id(env: dict, name: str) -> int:
    with _api_client(env) as client:
        response = client.get(f"{env['VIKUNJA_URL']}/labels")
        response.raise_for_status()
        label = next(item for item in response.json() if item["title"].lower() == name.lower())
        return label["id"]


def _api_patch_task(env: dict, task_id: int, payload: dict) -> None:
    with _api_client(env) as client:
        response = client.post(f"{env['VIKUNJA_URL']}/tasks/{task_id}", json=payload)
        response.raise_for_status()


def _api_add_label(env: dict, task_id: int, label_name: str) -> None:
    with _api_client(env) as client:
        response = client.put(
            f"{env['VIKUNJA_URL']}/tasks/{task_id}/labels",
            json={"label_id": _api_label_id(env, label_name)},
        )
        response.raise_for_status()


def _bucket_task_titles(env: dict, project_title: str, bucket_title: str) -> list[str]:
    data = _ls_nested(env)
    project = next(item for item in data["projects"] if item["title"] == project_title)
    bucket = next(item for item in project["buckets"] if item["title"] == bucket_title)
    return [task["title"] for task in bucket["tasks"]]


def _project_buckets(env: dict, project_title: str) -> list[dict]:
    data = _ls_nested(env)
    project = next(item for item in data["projects"] if item["title"] == project_title)
    return project["buckets"]


def _original_task(env: dict) -> dict:
    return min(_ls(env), key=lambda task: task["id"])


def test_ls_returns_seeded_task(pykja_env):
    tasks = _ls(pykja_env)
    assert len(tasks) == 1
    assert tasks[0]["title"] == "First Task"
    assert tasks[0]["done"] is False


def test_task_has_all_required_attributes(pykja_env):
    tasks = _ls(pykja_env)
    for task in tasks:
        missing = REQUIRED_TASK_ATTRS - set(task.keys())
        assert not missing, f"Task {task.get('id')} missing attributes: {missing}"


def test_ls_nested_shows_all_buckets_including_empty(pykja_env):
    data = _ls_nested(pykja_env)
    assert "projects" in data
    assert len(data["projects"]) >= 1

    project = next(
        (p for p in data["projects"] if p["title"] == "Test E2E Project"), None
    )
    assert project is not None
    assert project["updated"] is not None

    bucket_titles = {bucket["title"] for bucket in project["buckets"]}
    assert "Doing" in bucket_titles or "In Progress" in bucket_titles
    assert "Done" in bucket_titles

    for bucket in project["buckets"]:
        if bucket["title"] in ("To Do", "To-Do"):
            assert len(bucket["tasks"]) == 1
        else:
            assert len(bucket["tasks"]) == 0


def test_nested_tasks_have_all_attributes(pykja_env):
    nested_task_attrs = {
        "id",
        "title",
        "identifier",
        "priority",
        "labels",
        "done",
        "due_date",
        "percent_done",
        "related_tasks",
    }
    data = _ls_nested(pykja_env)
    for project in data["projects"]:
        for bucket in project["buckets"]:
            for task in bucket["tasks"]:
                missing = nested_task_attrs - set(task.keys())
                assert not missing, f"Task {task.get('id')} missing: {missing}"


def test_ls_formatted_renders_table(pykja_env):
    env = pykja_env.copy()
    env["COLUMNS"] = "200"

    result = _run(["task", "ls", "-f"], env)
    assert "ID" in result.stdout
    assert "Title" in result.stdout
    assert "Priority" in result.stdout


def test_top_level_help_prioritizes_noun_subcommands(pykja_env):
    result = _run(["--help"], pykja_env)
    assert "project" in result.stdout
    assert "task" in result.stdout
    assert "label" in result.stdout


def test_status_reports_seeded_user(pykja_env):
    result = _run(["status", "--json"], pykja_env)
    status = json.loads(result.stdout)
    assert status["username"] == "testuser"
    assert status["url"] == pykja_env["VIKUNJA_URL"]
    assert status["version"]


def test_status_fails_with_invalid_token(pykja_env):
    env = {**pykja_env, "VIKUNJA_TOKEN": "tk_" + "0" * 40}
    result = _run(["status"], env, check=False)
    assert result.returncode == 1
    assert "VIKUNJA_TOKEN" in result.stderr


def test_config_then_status_uses_file(pykja_env, tmp_path):
    env = {
        key: value
        for key, value in pykja_env.items()
        if key not in ("VIKUNJA_URL", "VIKUNJA_TOKEN")
    }
    env["XDG_CONFIG_HOME"] = str(tmp_path)

    configured = _run(
        ["config"],
        env,
        input=f"{pykja_env['VIKUNJA_URL']}\n{pykja_env['VIKUNJA_TOKEN']}\n",
    )
    assert configured.returncode == 0

    status = json.loads(_run(["status", "--json"], env).stdout)
    assert status["username"] == "testuser"
    assert status["token_source"] == str(tmp_path / "pykja" / "env")


def test_projects_returns_project_metadata(pykja_env):
    projects = _projects(pykja_env)
    project = next(
        (item for item in projects if item["title"] == "Test E2E Project"), None
    )
    assert project is not None
    assert isinstance(project["view_id"], int)
    assert project["updated"] is not None
    assert project["created"] is not None
    assert "buckets" not in project
    assert "task_count" not in project


def test_projects_lists_all_project_metadata(pykja_env):
    projects = _projects(pykja_env)
    project = next(item for item in projects if item["title"] == "Test E2E Project")

    assert set(project.keys()) >= {
        "id",
        "title",
        "color",
        "identifier",
        "description",
        "created",
        "updated",
        "is_archived",
        "is_favorite",
        "parent_project_id",
        "position",
        "view_id",
    }


def test_projects_filter_by_id_returns_matching_project(pykja_env):
    projects = json.loads(_run(["project", "ls", "2", "--json"], pykja_env).stdout)
    assert len(projects) == 1
    assert projects[0]["id"] == 2


def test_projects_formatted_renders_table(pykja_env):
    env = pykja_env.copy()
    env["COLUMNS"] = "200"

    result = _run(["project", "ls"], env)
    assert "ID" in result.stdout
    assert "Updated" in result.stdout
    assert "Title" in result.stdout


def test_project_create_adds_project(pykja_env):
    result = _run(
        ["project", "create", "CLI Project", "--description", "Created from test"],
        pykja_env,
    )
    assert result.returncode == 0
    output = _json_result(result)
    assert output["ok"] is True
    assert output["mutation"] == "project.create"
    assert output["project"]["title"] == "CLI Project"

    projects = _projects(pykja_env)
    created = next(
        (project for project in projects if project["title"] == "CLI Project"), None
    )
    assert created is not None
    assert created["description"] == "Created from test"


def test_project_rm_deletes_project(pykja_env):
    create = _run(["project", "create", "Disposable Project"], pykja_env)
    assert create.returncode == 0

    projects = _projects(pykja_env)
    created = next(
        (project for project in projects if project["title"] == "Disposable Project"), None
    )
    assert created is not None

    result = _run(["project", "rm", str(created["id"] )], pykja_env)
    assert result.returncode == 0
    assert _json_result(result) == {
        "ok": True,
        "mutation": "project.delete",
        "deleted": {"project_id": created["id"]},
    }

    projects = _projects(pykja_env)
    assert not any(project["id"] == created["id"] for project in projects)


def test_project_archive_and_unarchive_toggle_is_archived(pykja_env):
    create = _run(["project", "create", "Archive Toggle Project"], pykja_env)
    assert create.returncode == 0

    projects = _projects(pykja_env)
    created = next(
        (project for project in projects if project["title"] == "Archive Toggle Project"),
        None,
    )
    assert created is not None
    assert created["is_archived"] is False

    archive = _run(["project", "archive", str(created["id"] )], pykja_env)
    assert archive.returncode == 0
    output = _json_result(archive)
    assert output["mutation"] == "project.archive"
    assert output["project"]["is_archived"] is True

    projects = _projects(pykja_env)
    assert not any(project["id"] == created["id"] for project in projects)

    projects = json.loads(
        _run(["project", "ls", "--archived", "--json"], pykja_env).stdout
    )
    archived = next(project for project in projects if project["id"] == created["id"])
    assert archived["is_archived"] is True

    unarchive = _run(["project", "unarchive", str(created["id"] )], pykja_env)
    assert unarchive.returncode == 0
    output = _json_result(unarchive)
    assert output["mutation"] == "project.unarchive"
    assert output["project"]["is_archived"] is False

    projects = _projects(pykja_env)
    restored = next(project for project in projects if project["id"] == created["id"])
    assert restored["is_archived"] is False


def test_project_bucket_create_adds_bucket_to_board(pykja_env):
    result = _run(["project", "bucket", "create", "2", "In Review"], pykja_env)
    assert result.returncode == 0
    output = _json_result(result)
    assert output["mutation"] == "project.bucket.create"
    assert output["bucket"]["title"] == "In Review"

    buckets = _project_buckets(pykja_env, "Test E2E Project")
    created = next(
        (bucket for bucket in buckets if bucket["title"] == "In Review"), None
    )
    assert created is not None
    assert created["tasks"] == []


def test_task_project_set_moves_task_to_child_project(pykja_env):
    create_project = _run(
        ["project", "create", "Child Project", "--parent", "2"], pykja_env
    )
    assert create_project.returncode == 0

    projects = _projects(pykja_env)
    child_project = next(
        (project for project in projects if project["title"] == "Child Project"), None
    )
    assert child_project is not None

    create_bucket = _run(
        ["project", "bucket", "create", str(child_project["id"]), "Inbox"], pykja_env
    )
    assert create_bucket.returncode == 0

    create_task = _run(
        [
            "task", "create", "2", "Cross Project Task",
            "--priority", "high",
            "--labels", "bug",
            "--due-date", "2026-06-01T12:00:00Z",
        ],
        pykja_env,
    )
    assert create_task.returncode == 0

    original_task = next(
        task for task in _ls(pykja_env) if task["title"] == "Cross Project Task"
    )
    describe = _run(
        ["task", "patch", str(original_task["id"]), "description=Keep me"], pykja_env
    )
    assert describe.returncode == 0

    result = _run(
        [
            "task", "project", "set",
            str(original_task["id"]), str(child_project["id"]),
            "--bucket", "inbox",
        ],
        pykja_env,
    )
    assert result.returncode == 0
    output = _assert_task_mutation(result, "task.project.set")
    assert output["task"]["project"] == "Child Project"
    assert output["task"]["bucket"] == "Inbox"

    updated_task = _task(pykja_env, original_task["id"])
    assert updated_task["project_id"] == child_project["id"]
    assert updated_task["project"] == "Child Project"
    assert updated_task["bucket"] == "Inbox"
    # Moving between projects must not clear other fields.
    assert updated_task["title"] == "Cross Project Task"
    assert updated_task["description"] == "Keep me"
    assert updated_task["priority"] == "high"
    assert updated_task["labels"] == ["bug"]
    assert updated_task["due_date"] == "2026-06-01T12:00:00Z"

    cleanup = _run(["task", "rm", str(original_task["id"])], pykja_env)
    assert cleanup.returncode == 0


def test_labels_lists_seeded_labels(pykja_env):
    labels = _labels(pykja_env)
    titles = {label["title"] for label in labels}
    assert "bug" in titles
    assert "feature" in titles


def test_label_create_adds_label(pykja_env):
    result = _run(
        ["label", "create", "system-reminder", "--color", "ffaa00"], pykja_env
    )
    assert result.returncode == 0
    output = _json_result(result)
    assert output["mutation"] == "label.create"
    assert output["label"]["title"] == "system-reminder"

    labels = _labels(pykja_env)
    created = next(
        (label for label in labels if label["title"] == "system-reminder"), None
    )
    assert created is not None
    assert created["color"] == "ffaa00"


@pytest.mark.parametrize("formatted", [False, True])
def test_label_color_persists_without_changing_metadata(pykja_env, formatted):
    with httpx.Client(
        headers={"Authorization": f"Bearer {pykja_env['VIKUNJA_TOKEN']}"}
    ) as client:
        labels_url = f"{pykja_env['VIKUNJA_URL']}/labels"
        response = client.put(
            labels_url,
            json={
                "title": "Format test" if formatted else "Recolor me",
                "description": "Keep this description",
                "hex_color": "ff0000",
            },
        )
        original = response.raise_for_status().json()
        label_id = original["id"]

        args = ["label", "color", str(label_id)]
        if formatted:
            result = _run([*args, "#ff8800", "-f"], pykja_env)
            assert f"Label {label_id} color changed to #ff8800." in result.stdout
        else:
            output = _json_result(_run([*args, "ff8800"], pykja_env))
            assert output["ok"] is True
            assert output["mutation"] == "label.color"
            assert output["label"]["hex_color"] == "ff8800"

        updated = client.get(f"{labels_url}/{label_id}").raise_for_status().json()
        assert updated["hex_color"] == "ff8800"
        assert updated["title"] == original["title"]
        assert updated["description"] == original["description"]


def test_task_returns_detailed_context(pykja_env):
    tasks = _ls(pykja_env)
    task = _task(pykja_env, tasks[0]["id"])
    assert task["title"] == "First Task"
    assert task["project"] == "Test E2E Project"
    assert task["bucket"] in ("To Do", "To-Do")
    assert "description" in task


def test_subtasks_empty_by_default(pykja_env):
    tasks = _ls(pykja_env)
    assert _subtasks(pykja_env, tasks[0]["id"]) == []


def test_patch_title(pykja_env):
    tasks = _ls(pykja_env)
    task_id = str(tasks[0]["id"])

    result = _run(["task", "patch", task_id, "title=Patched Title"], pykja_env)
    output = _assert_task_mutation(result, "task.patch")
    assert output["task"]["title"] == "Patched Title"
    assert output["patched"] == {"title": "Patched Title"}

    updated = _ls(pykja_env)
    assert updated[0]["title"] == "Patched Title"


def test_patch_priority(pykja_env):
    tasks = _ls(pykja_env)
    task_id = str(tasks[0]["id"])

    _run(["task", "patch", task_id, "priority=urgent"], pykja_env)

    updated = _ls(pykja_env)
    assert updated[0]["priority"] == "urgent"


def test_done_then_patch_description_preserves_done_state(pykja_env):
    tasks = _ls(pykja_env)
    task_id = str(tasks[0]["id"])

    _run(["task", "done", task_id], pykja_env)
    _run(["task", "patch", task_id, "description=Done and described"], pykja_env)

    updated = _task(pykja_env, int(task_id))
    assert updated["done"] is True
    assert updated["description"] == "Done and described"


def test_patch_description_then_done_preserves_description(pykja_env):
    tasks = _ls(pykja_env)
    task_id = str(tasks[0]["id"])

    _run(["task", "patch", task_id, "description=Describe then done"], pykja_env)
    _run(["task", "done", task_id], pykja_env)

    updated = _task(pykja_env, int(task_id))
    assert updated["done"] is True
    assert updated["description"] == "Describe then done"


def test_patch_supports_done_and_description_together(pykja_env):
    tasks = _ls(pykja_env)
    task_id = str(tasks[0]["id"])

    _run(
        [
            "task",
            "patch",
            task_id,
            "done=true",
            "description=Combined patch description",
        ],
        pykja_env,
    )

    updated = _task(pykja_env, int(task_id))
    assert updated["done"] is True
    assert updated["description"] == "Combined patch description"


def test_patch_invalid_format_fails(pykja_env):
    tasks = _ls(pykja_env)
    task_id = str(tasks[0]["id"])

    result = _run(["task", "patch", task_id, "badformat"], pykja_env, check=False)
    assert result.returncode != 0


def test_label_add(pykja_env):
    tasks = _ls(pykja_env)
    task_id = str(tasks[0]["id"])

    result = _run(["task", "label", "add", task_id, "bug"], pykja_env)
    output = _assert_task_mutation(result, "task.label.add")
    assert "bug" in output["task"]["labels"]

    updated = _ls(pykja_env)
    assert "bug" in updated[0]["labels"]


def test_label_add_second(pykja_env):
    tasks = _ls(pykja_env)
    task_id = str(tasks[0]["id"])

    _run(["task", "label", "add", task_id, "feature"], pykja_env)

    updated = _ls(pykja_env)
    assert "bug" in updated[0]["labels"]
    assert "feature" in updated[0]["labels"]


def test_label_remove(pykja_env):
    tasks = _ls(pykja_env)
    task_id = str(tasks[0]["id"])

    result = _run(["task", "label", "rm", task_id, "bug"], pykja_env)
    output = _assert_task_mutation(result, "task.label.remove")
    assert "bug" not in output["task"]["labels"]

    updated = _ls(pykja_env)
    assert "bug" not in updated[0]["labels"]
    assert "feature" in updated[0]["labels"]


def test_label_invalid_action_fails(pykja_env):
    tasks = _ls(pykja_env)
    task_id = str(tasks[0]["id"])

    result = _run(["task", "label", "toggle", task_id, "bug"], pykja_env, check=False)
    assert result.returncode != 0


def test_move_advances_bucket(pykja_env):
    tasks = _ls(pykja_env)
    task_id = str(tasks[0]["id"])
    original_bucket = tasks[0]["bucket"]

    result = _run(["task", "move", task_id], pykja_env)
    output = _assert_task_mutation(result, "task.move")
    assert len(output["affected_buckets"]) >= 1

    updated = _ls(pykja_env)
    assert updated[0]["bucket"] != original_bucket


def test_move_to_explicit_bucket(pykja_env):
    tasks = _ls(pykja_env)
    task_id = str(tasks[0]["id"])
    project = _project_buckets(pykja_env, "Test E2E Project")
    done_bucket = next(bucket for bucket in project if bucket["title"] == "Done")

    _run(["task", "move", task_id, "--bucket", str(done_bucket["id"])], pykja_env)

    updated = _ls(pykja_env)
    moved_task = next(task for task in updated if str(task["id"]) == task_id)
    assert moved_task["bucket"] == "Done"


def test_move_to_bucket_by_title(pykja_env):
    tasks = _ls(pykja_env)
    task_id = str(tasks[0]["id"])

    _run(["task", "move", task_id, "--bucket", "Done"], pykja_env)

    updated = _ls(pykja_env)
    moved_task = next(task for task in updated if str(task["id"]) == task_id)
    assert moved_task["bucket"] == "Done"


def test_move_to_previous_bucket(pykja_env):
    tasks = _ls(pykja_env)
    task_id = str(tasks[0]["id"])

    _run(["task", "move", task_id, "--previous"], pykja_env)

    updated = _ls(pykja_env)
    moved_task = next(task for task in updated if str(task["id"]) == task_id)
    assert moved_task["bucket"] == "Doing"


def test_move_previous_conflicts_with_explicit_bucket(pykja_env):
    tasks = _ls(pykja_env)
    task_id = str(tasks[0]["id"])
    project = _project_buckets(pykja_env, "Test E2E Project")
    done_bucket = next(bucket for bucket in project if bucket["title"] == "Done")

    result = _run(
        ["task", "move", task_id, "--previous", "--bucket", str(done_bucket["id"])],
        pykja_env,
        check=False,
    )
    assert result.returncode != 0
    assert "Use either --bucket or --previous" in result.stderr


def test_done_marks_task_done_in_ls(pykja_env):
    tasks = _ls(pykja_env)
    assert len(tasks) >= 1
    task_id = str(tasks[0]["id"])

    result = _run(["task", "done", task_id], pykja_env)
    output = _assert_task_mutation(result, "task.done")
    assert output["task"]["done"] is True

    remaining = _ls(pykja_env)
    done_task = next((task for task in remaining if str(task["id"]) == task_id), None)
    assert done_task is not None
    assert done_task["done"] is True


def test_done_keeps_task_in_ls(pykja_env):
    tasks = _ls(pykja_env)
    assert len(tasks) == 1
    assert tasks[0]["done"] is True


def test_nested_after_done_still_shows_buckets(pykja_env):
    data = _ls_nested(pykja_env)
    project = next(
        (item for item in data["projects"] if item["title"] == "Test E2E Project"), None
    )
    assert project is not None
    assert len(project["buckets"]) >= 3
    assert sum(len(bucket["tasks"]) for bucket in project["buckets"]) == 1
    assert (
        sum(
            1
            for bucket in project["buckets"]
            for task in bucket["tasks"]
            if task["done"] is True
        )
        == 1
    )


def test_reopen_marks_task_not_done(pykja_env):
    tasks = _ls(pykja_env)
    task_id = str(tasks[0]["id"])

    result = _run(["task", "reopen", task_id], pykja_env)
    output = _assert_task_mutation(result, "task.reopen")
    assert output["task"]["done"] is False

    reopened = _ls(pykja_env)
    reopened_task = next(task for task in reopened if str(task["id"]) == task_id)
    assert reopened_task["done"] is False


def test_create_task(pykja_env):
    project_id = 2
    result = _run(["task", "create", str(project_id), "Test Create"], pykja_env)
    assert result.returncode == 0, result.stderr
    output = _assert_task_mutation(result, "task.create")
    assert output["task"]["title"] == "Test Create"

    tasks = _ls(pykja_env)
    new_task = next((task for task in tasks if task["title"] == "Test Create"), None)
    assert new_task is not None
    assert new_task["project_id"] == project_id


def test_create_task_in_bucket_by_title(pykja_env):
    project_id = 2
    result = _run(
        ["task", "create", str(project_id), "Bucket Named Create", "--bucket", "Done"],
        pykja_env,
    )
    assert result.returncode == 0, result.stderr

    tasks = _ls(pykja_env)
    new_task = next((task for task in tasks if task["title"] == "Bucket Named Create"), None)
    assert new_task is not None
    assert new_task["bucket"] == "Done"


def test_create_task_in_missing_bucket_fails(pykja_env):
    project_id = 2
    result = _run(
        ["task", "create", str(project_id), "Missing Bucket Create", "--bucket", "Missing"],
        pykja_env,
        check=False,
    )
    assert result.returncode != 0
    assert "Bucket Missing not found in project 2" in result.stderr


def test_create_task_with_priority(pykja_env):
    project_id = 2
    _run(
        ["task", "create", str(project_id), "Task with priority", "-p", "high"],
        pykja_env,
    )

    tasks = _ls(pykja_env)
    new_task = next(
        (task for task in tasks if task["title"] == "Task with priority"), None
    )
    assert new_task is not None
    assert new_task["priority"] == "high"


def test_create_task_with_due_date_persists(pykja_env):
    project_id = 2
    due_date = "2026-04-20T09:00:00Z"

    _run(
        ["task", "create", str(project_id), "Task with due date", "-d", due_date],
        pykja_env,
    )

    tasks = _ls(pykja_env)
    new_task = next(
        (task for task in tasks if task["title"] == "Task with due date"), None
    )
    assert new_task is not None

    fetched_task = _task(pykja_env, new_task["id"])
    assert fetched_task["due_date"] == due_date


def test_create_task_with_labels_persists(pykja_env):
    project_id = 2

    _run(
        ["task", "create", str(project_id), "Task with labels", "--labels", "bug,feature"],
        pykja_env,
    )

    tasks = _ls(pykja_env, "--label", "bug")
    new_task = next((task for task in tasks if task["title"] == "Task with labels"), None)
    assert new_task is not None
    assert sorted(label.lower() for label in new_task["labels"]) == ["bug", "feature"]


@pytest.mark.parametrize("no_context", [False, True])
def test_create_task_output_includes_labels_and_due_date(pykja_env, no_context):
    due_date = "2026-04-21T09:00:00Z"
    title = f"Create output {no_context}"
    args = ["task", "create", "2", title, "--labels", "bug", "-d", due_date]
    if no_context:
        args.append("--no-context")

    output = _json_result(_run(args, pykja_env))

    assert output["task"]["title"] == title
    assert output["task"]["labels"] == ["bug"]
    assert output["task"]["due_date"] == due_date
    project_id = 2

    result = _run(
        ["task", "create", str(project_id), "Task bad label", "--labels", "missing-label"],
        pykja_env,
        check=False,
    )

    assert result.returncode != 0
    assert "Unknown label: missing-label" in result.stderr
    assert not any(task["title"] == "Task bad label" for task in _ls(pykja_env))


def test_ls_filters_by_title_label_and_due_date(pykja_env):
    project_id = 2
    create = _run(
        ["task", "create", str(project_id), "Filter Target"],
        pykja_env,
    )
    assert create.returncode == 0, create.stderr
    created_task = next(task for task in _ls(pykja_env) if task["title"] == "Filter Target")

    _run(["task", "label", "add", str(created_task["id"]), "bug"], pykja_env)
    _run(
        [
            "task",
            "patch",
            str(created_task["id"]),
            "due_date=2026-04-20T09:00:00Z",
        ],
        pykja_env,
    )

    tasks = _ls(pykja_env, "--title", "target")
    assert [task["title"] for task in tasks] == ["Filter Target"]

    tasks = _ls(pykja_env, "--label", "bug")
    assert any(task["title"] == "Filter Target" for task in tasks)
    assert all("bug" in [label.lower() for label in task["labels"]] for task in tasks)

    tasks = _ls(pykja_env, "--due-date", "2026-04-20")
    assert any(task["id"] == created_task["id"] for task in tasks)
    assert all((task["due_date"] or "").startswith("2026-04-20") for task in tasks)


def test_ls_fresh_exposes_fresh_metadata_for_api_injected_task(pykja_env):
    due_date = "2026-05-01T12:00:00Z"
    task_id = _api_create_task(pykja_env, "API Injected Task")
    _api_patch_task(
        pykja_env,
        task_id,
        {
            "description": "Injected by direct API client",
            "due_date": due_date,
        },
    )
    _api_add_label(pykja_env, task_id, "bug")

    listed = next(task for task in _ls(pykja_env, "--fresh") if task["id"] == task_id)
    fetched = _task(pykja_env, task_id)

    assert listed["title"] == fetched["title"]
    assert listed["due_date"] == fetched["due_date"] == due_date
    assert listed.get("description") == fetched["description"]
    assert listed.get("created") == fetched["created"]
    assert listed.get("updated") == fetched["updated"]
    assert listed["labels"] == fetched["labels"]


def test_ls_filters_use_fresh_metadata_for_api_injected_task(pykja_env):
    due_date = "2026-05-02T12:00:00Z"
    task_id = _api_create_task(pykja_env, "API Filter Freshness")
    _api_patch_task(pykja_env, task_id, {"due_date": due_date})
    _api_add_label(pykja_env, task_id, "feature")

    label_filtered = _ls(pykja_env, "--label", "feature")
    due_date_filtered = _ls(pykja_env, "--due-date", "2026-05-02")

    assert any(task["id"] == task_id for task in label_filtered)
    assert any(task["id"] == task_id for task in due_date_filtered)


def test_ls_project_filters_keep_done_tasks_when_view_omits_them(pykja_env):
    due_date = "2026-05-03T12:00:00Z"
    project_id = pykja_env["TEST_PROJECT_ID"]
    task_id = _api_create_task(pykja_env, "Done Filter Retention")
    _api_patch_task(pykja_env, task_id, {"due_date": due_date})
    _api_add_label(pykja_env, task_id, "bug")

    _run(["task", "done", str(task_id)], pykja_env)

    filtered = _ls(
        pykja_env,
        project_id,
        "--label",
        "bug",
        "--due-date",
        "2026-05-03",
        "--fresh",
    )
    retained = next((task for task in filtered if task["id"] == task_id), None)

    assert retained is not None
    assert retained["done"] is True
    assert retained["project_id"] == int(project_id)
    assert retained["project"] == "Test E2E Project"
    assert retained["bucket"] == "Done"


def test_ls_raw_description_preserves_html(pykja_env):
    html_description = "<p>Raw <strong>HTML</strong> body</p><ul><li>One</li></ul>"
    _run(["task", "create", "2", "Raw Description Task"], pykja_env)
    task_id = next(
        task["id"] for task in _ls(pykja_env) if task["title"] == "Raw Description Task"
    )
    _run(["task", "patch", str(task_id), f"description={html_description}"], pykja_env)

    normalized = next(
        task for task in _ls(pykja_env, "--title", "Raw Description") if task["id"] == task_id
    )
    raw = next(
        task
        for task in _ls(pykja_env, "--raw-description", "--title", "Raw Description")
        if task["id"] == task_id
    )

    assert normalized["description"] == "Raw HTML body\n\n- One"
    assert raw["description"] == html_description


def test_task_get_raw_description_preserves_html(pykja_env):
    html_description = "<p>Task <em>body</em></p><ul><li>Alpha</li></ul>"
    task_id = _api_create_task(pykja_env, "Raw Get Description Task")
    _api_patch_task(pykja_env, task_id, {"description": html_description})

    normalized = _task(pykja_env, task_id)
    raw = _task_raw(pykja_env, task_id)

    assert normalized["description"] == "Task body\n\n- Alpha"
    assert raw["description"] == html_description


def test_subtask_create_adds_child_relation(pykja_env):
    parent = _original_task(pykja_env)

    result = _run(
        ["task", "subtask", "create", str(parent["id"]), "Child Task"], pykja_env
    )
    assert result.returncode == 0
    output = _assert_task_mutation(result, "task.subtask.create")
    assert output["parent_id"] == parent["id"]
    assert any(task["title"] == "Child Task" for task in output["relations"]["subtask"])

    subtasks = _subtasks(pykja_env, parent["id"])
    child = next((task for task in subtasks if task["title"] == "Child Task"), None)
    assert child is not None


def test_subtask_add_and_remove_existing_task(pykja_env):
    parent = _original_task(pykja_env)
    existing = next(
        task for task in _ls(pykja_env) if task["title"] == "Task with priority"
    )

    add = _run(["task", "subtask", "add", str(parent["id"]), str(existing["id"])], pykja_env)
    add_output = _assert_task_mutation(add, "task.subtask.add")
    assert add_output["parent_id"] == parent["id"]

    subtasks = _subtasks(pykja_env, parent["id"])
    assert any(task["id"] == existing["id"] for task in subtasks)

    remove = _run(["task", "subtask", "rm", str(parent["id"]), str(existing["id"])], pykja_env)
    remove_output = _assert_task_mutation(remove, "task.subtask.remove")
    assert remove_output["parent_id"] == parent["id"]

    subtasks = _subtasks(pykja_env, parent["id"])
    assert not any(task["id"] == existing["id"] for task in subtasks)


def test_order_repositions_tasks_within_bucket(pykja_env):
    project_id = 2
    _run(["task", "create", str(project_id), "Order One"], pykja_env)
    _run(["task", "create", str(project_id), "Order Two"], pykja_env)

    tasks = _ls(pykja_env)
    order_one = next(task for task in tasks if task["title"] == "Order One")
    order_two = next(task for task in tasks if task["title"] == "Order Two")

    result = _run(
        ["task", "order", str(order_two["id"]), "--before", str(order_one["id"])],
        pykja_env,
    )
    output = _assert_task_mutation(result, "task.order")
    assert len(output["affected_buckets"]) == 1

    titles = _bucket_task_titles(pykja_env, "Test E2E Project", order_one["bucket"])
    assert titles.index("Order Two") < titles.index("Order One")


def test_order_supports_bottom_and_top(pykja_env):
    tasks = _ls(pykja_env)
    order_one = next(task for task in tasks if task["title"] == "Order One")
    order_two = next(task for task in tasks if task["title"] == "Order Two")

    _run(["task", "order", str(order_two["id"]), "--bottom"], pykja_env)
    titles = _bucket_task_titles(pykja_env, "Test E2E Project", order_one["bucket"])
    assert titles[-1] == "Order Two"

    _run(["task", "order", str(order_two["id"]), "--top"], pykja_env)
    titles = _bucket_task_titles(pykja_env, "Test E2E Project", order_one["bucket"])
    assert titles[0] == "Order Two"


def test_order_requires_single_strategy(pykja_env):
    tasks = _ls(pykja_env)
    order_one = next(task for task in tasks if task["title"] == "Order One")
    order_two = next(task for task in tasks if task["title"] == "Order Two")

    result = _run(
        [
            "task",
            "order",
            str(order_two["id"]),
            "--before",
            str(order_one["id"]),
            "--top",
        ],
        pykja_env,
        check=False,
    )
    assert result.returncode != 0
    assert "Choose exactly one" in result.stderr


def test_rm_deletes_task(pykja_env):
    tasks = _ls(pykja_env)
    doomed = next(task for task in tasks if task["title"] == "Test Create")

    result = _run(["task", "rm", str(doomed["id"])], pykja_env)
    output = _json_result(result)
    assert output["ok"] is True
    assert output["mutation"] == "task.delete"
    assert output["deleted"] == {"task_id": doomed["id"]}
    assert len(output["affected_buckets"]) == 1

    remaining = _ls(pykja_env)
    assert not any(task["id"] == doomed["id"] for task in remaining)


def test_errors_go_to_stderr(pykja_env):
    result = _run(["task", "get", "999999"], pykja_env, check=False)
    assert result.returncode == 1
    assert result.stdout == ""
    assert result.stderr.strip() == "Error: This task does not exist"


def test_task_ls_skips_archived_projects_unless_requested(pykja_env):
    created = _json_result(_run(["project", "create", "Archived Board"], pykja_env))
    project_id = str(created["project"]["id"])
    _run(["task", "create", project_id, "Task On Archived Board"], pykja_env)
    _run(["project", "archive", project_id], pykja_env)

    def titles(*args: str) -> set[str]:
        return {task["title"] for task in _ls(pykja_env, *args)}

    assert "Task On Archived Board" not in titles()
    assert "Task On Archived Board" in titles("--archived")
    assert "Task On Archived Board" in titles(project_id)

    _run(["project", "rm", project_id], pykja_env)


def test_subtask_of_done_task_is_not_created_done(pykja_env):
    project_id = pykja_env["TEST_PROJECT_ID"]
    parent = _assert_task_mutation(
        _run(["task", "create", project_id, "Finished Parent", "--bucket", "Done"], pykja_env),
        "task.create",
    )["task"]
    assert parent["done"] is True

    result = _run(
        ["task", "subtask", "create", str(parent["id"]), "Follow-up"], pykja_env
    )
    child = _assert_task_mutation(result, "task.subtask.create")["task"]
    assert child["done"] is False
    assert child["bucket"] != "Done"
    relations = _json_result(result)["relations"]["subtask"]
    assert child["id"] in [task["id"] for task in relations]
