# pykja

`pykja` is a command-line client for [Vikunja](https://vikunja.io/) that talks to the API directly.

It is aimed at fast terminal usage for listing, creating, moving, patching, labeling, and reordering tasks on Vikunja kanban boards.

## Requirements

- Python 3.13+
- A reachable Vikunja instance
- A Vikunja API token
- A Vikunja API base URL ending in `/api/v1`

## Installation

```bash
pip install pykja
```

## Configuration

Set these environment variables before using the CLI:

```bash
export VIKUNJA_URL="https://your-vikunja.example.com/api/v1"
export VIKUNJA_TOKEN="tk_your_token_here"
```

Optional logging controls:

```bash
export PYKJA_LOG_LEVEL="INFO"
export PYKJA_LOG_FORMAT="auto"   # auto | console | json
```

## Usage

Show top-level help:

```bash
pykja --help
```

Common commands:

```bash
pykja project ls
pykja project ls --json
pykja project ls --archived
pykja project create "New Project" --description "Created from CLI"
pykja project rm 12
pykja project archive 12
pykja project unarchive 12

pykja label ls
pykja label create bug --color ff0000
pykja label color 12 ff8800

pykja task ls
pykja task ls --title release --label bug --due-date 2026-04-20
pykja task ls --fresh
pykja task ls --raw-description
pykja task ls -f
pykja task ls -n
pykja task get 42
pykja task get 42 --raw-description

pykja task create 2 "Ship PyPI release" --priority high
pykja task create 2 "Fix login" --labels bug,feature
pykja task create 2 "Standup" --bucket "Done"
pykja task patch 42 title="Updated title" due_date=2026-04-20T09:00:00Z
pykja task done 42
pykja task reopen 42

pykja task label add 42 bug
pykja task label rm 42 bug

pykja task move 42
pykja task move 42 --previous
pykja task move 42 --bucket 12
pykja task move 42 --bucket "Done"
pykja task order 42 --top
pykja task order 42 --before 41

pykja task subtask ls 42
pykja task subtask create 42 "Write release notes"
pykja task subtask add 42 77
pykja task subtask rm 42 77
```

## Output

- `pykja project ls` renders a compact table of active projects.
- `pykja project ls --archived` includes archived projects.
- `pykja project ls --json` returns project metadata as JSON.
- `pykja task ls` returns flat JSON task data.
- `pykja task ls --fresh` hydrates each task with full task metadata.
- `pykja task ls --raw-description` returns raw task HTML descriptions without normalization.
- `pykja task ls -n` returns nested `projects -> buckets -> tasks` JSON.
- `pykja task ls -f` renders a compact task table.
- `pykja task get --raw-description` returns raw task HTML description without normalization.
- `pykja task create --labels` expects labels to already exist and adds them after task creation.
- In kanban projects, `task create` defaults to first bucket when `--bucket` is omitted.
- `task create --bucket` and `task move --bucket` accept either bucket ID or exact bucket title.
- After `task create` or `task move`, task is expected to appear in target bucket in `pykja task ls` and `pykja task ls -n`.
- Mutation commands return structured JSON on stdout by default.
- Mutation commands accept `--formatted` / `-f` for human-readable status output.
- Logs are written to stderr and are separate from JSON stdout.

Project fields:

```text
id, title, color, identifier, description, created, updated,
is_archived, is_favorite, parent_project_id, position, view_id
```

Task fields:

```text
id, title, identifier, bucket_id, bucket,
project_id, project, project_color,
priority, labels, done, due_date, percent_done, related_tasks
```

Mutation responses use a stable envelope:

```json
{
  "ok": true,
  "mutation": "task.done",
  "task": {
    "id": 123,
    "identifier": "PRJ-1",
    "title": "Example",
    "description": "...",
    "done": true,
    "priority": "high",
    "labels": ["work"],
    "due_date": "2026-05-28T12:00:00Z",
    "percent_done": 1,
    "related_tasks": {"subtask": []},
    "created": "...",
    "updated": "...",
    "project_id": 40,
    "bucket_id": 9,
    "bucket": "Done",
    "project": "Work",
    "project_color": "..."
  }
}
```

Task mutations return the same normalized task fields as `task get` / `task ls`.

Move, reorder, and delete mutations include affected bucket order:

```json
{
  "ok": true,
  "mutation": "task.move",
  "task": {},
  "affected_buckets": [
    {
      "project_id": 40,
      "bucket_id": 9,
      "title": "Done",
      "task_ids": [123, 4, 5]
    }
  ]
}
```

Task delete responses return the deleted task ID instead of a task object:

```json
{
  "ok": true,
  "mutation": "task.delete",
  "deleted": {"task_id": 123},
  "affected_buckets": []
}
```

Subtask mutations include the parent relation state:

```json
{
  "ok": true,
  "mutation": "task.subtask.add",
  "parent_id": 100,
  "task": {},
  "relations": {
    "subtask": [
      {"id": 123, "title": "Child", "done": false}
    ]
  }
}
```

## Notes

- `pykja project ls` is metadata-only and makes a single `GET /projects` request.
- `pykja project ls --archived` makes an additional request for archived projects.
- Task and bucket commands expect the target project to have a kanban view and buckets.
- Parent project information is exposed as `parent_project_id`.
- HTML descriptions returned by Vikunja are normalized to plain text for CLI output.
