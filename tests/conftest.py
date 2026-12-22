import os
import subprocess
import time
from pathlib import Path

import httpx
import pytest


@pytest.fixture(autouse=True)
def _isolate_vikunja_env(monkeypatch, tmp_path):
    """Keep the developer's real Vikunja credentials and config file out of tests."""
    monkeypatch.delenv("VIKUNJA_URL", raising=False)
    monkeypatch.delenv("VIKUNJA_TOKEN", raising=False)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))


@pytest.fixture(scope="session")
def vikunja_env():
    """Starts a local Vikunja docker container and seeds a user/project."""
    tests_dir = Path(__file__).parent
    compose_file = tests_dir / "docker-compose.yml"

    subprocess.run(
        [
            "docker",
            "compose",
            "-f",
            str(compose_file),
            "down",
            "-v",
            "--remove-orphans",
        ],
        check=False,
    )
    subprocess.run(
        ["docker", "compose", "-f", str(compose_file), "rm", "-fsv"],
        check=False,
    )
    subprocess.run(
        ["docker", "compose", "-f", str(compose_file), "up", "-d"], check=True
    )

    base_url = "http://localhost:3456/api/v1"
    for _ in range(30):
        try:
            response = httpx.get(f"{base_url}/info")
            if response.status_code == 200:
                break
        except Exception:
            pass
        time.sleep(1)
    else:
        subprocess.run(
            ["docker", "compose", "-f", str(compose_file), "down", "-v"], check=False
        )
        pytest.fail("Vikunja failed to start in time.")

    httpx.post(
        f"{base_url}/register",
        json={
            "username": "testuser",
            "email": "test@example.com",
            "password": "testpassword",
        },
    )
    response = httpx.post(
        f"{base_url}/login",
        json={"username": "testuser", "password": "testpassword"},
    )
    token = response.json().get("token")

    client = httpx.Client(headers={"Authorization": f"Bearer {token}"})

    response = client.put(f"{base_url}/projects", json={"title": "Test E2E Project"})
    project_id = response.json()["id"]

    response = client.put(
        f"{base_url}/projects/{project_id}/views",
        json={"title": "Kanban", "view_kind": "kanban"},
    )
    view_id = response.json()["id"]

    response = client.put(
        f"{base_url}/projects/{project_id}/views/{view_id}/buckets",
        json={"title": "To Do", "project_view_id": view_id},
    )
    bucket_todo = response.json()["id"]

    response = client.put(
        f"{base_url}/projects/{project_id}/views/{view_id}/buckets",
        json={"title": "Doing", "project_view_id": view_id},
    )
    bucket_doing = response.json()["id"]

    response = client.put(
        f"{base_url}/projects/{project_id}/views/{view_id}/buckets",
        json={"title": "Done", "project_view_id": view_id},
    )
    bucket_done = response.json()["id"]

    response = client.put(
        f"{base_url}/projects/{project_id}/tasks",
        json={"title": "First Task", "bucket_id": bucket_todo},
    )
    task_id = response.json()["id"]

    client.put(f"{base_url}/labels", json={"title": "bug", "hex_color": "ff0000"})
    client.put(f"{base_url}/labels", json={"title": "feature", "hex_color": "00ff00"})

    yield {
        "VIKUNJA_URL": base_url,
        "VIKUNJA_TOKEN": token,
        "TEST_PROJECT_ID": str(project_id),
        "TEST_VIEW_ID": str(view_id),
        "TEST_BUCKET_TODO": str(bucket_todo),
        "TEST_BUCKET_DOING": str(bucket_doing),
        "TEST_BUCKET_DONE": str(bucket_done),
        "TEST_TASK_ID": str(task_id),
    }

    subprocess.run(
        ["docker", "compose", "-f", str(compose_file), "down", "-v"], check=True
    )


@pytest.fixture(scope="session")
def pykja_env(vikunja_env, tmp_path_factory):
    """Environment for running the CLI directly against test Vikunja."""
    env = os.environ.copy()
    env["XDG_CONFIG_HOME"] = str(tmp_path_factory.mktemp("xdg"))
    env["VIKUNJA_URL"] = vikunja_env["VIKUNJA_URL"]
    env["VIKUNJA_TOKEN"] = vikunja_env["VIKUNJA_TOKEN"]
    for key, value in vikunja_env.items():
        if key.startswith("TEST_"):
            env[key] = value
    yield env
