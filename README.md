# pykja

[![CI](https://github.com/zakhiy/pykja/actions/workflows/ci.yml/badge.svg)](https://github.com/zakhiy/pykja/actions/workflows/ci.yml)
[![PyPI](https://img.shields.io/pypi/v/pykja)](https://pypi.org/project/pykja/)
[![Python](https://img.shields.io/pypi/pyversions/pykja)](https://pypi.org/project/pykja/)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](https://github.com/zakhiy/pykja/blob/main/LICENSE)

pykja is a command-line client for [Vikunja](https://vikunja.io/). It works on the kanban view of your
projects: you can list tasks by bucket, move them between buckets, reorder them, and create or edit
them without opening the web interface.

Commands print JSON by default, so the output can be piped into `jq` or read by scripts. Add `-f` to
get a table or a one-line status instead.

[Installation](#installation) • [How to use](#how-to-use) • [Configuration](#configuration)

## Features

* List tasks as flat JSON, nested JSON (project → bucket → task), or a table.
* Filter tasks by title, label, and due date.
* Move a task to the next or previous bucket, or to a bucket by ID or name.
* Reorder tasks within a bucket.
* Create, edit, complete, and delete tasks. Manage labels and subtasks.
* Create, archive, and delete projects, and add buckets to them.
* Commands that change a task print the updated task and the new task order of every bucket they touched.

## Demo

![Listing a board, reordering a task, and moving tasks between buckets](https://raw.githubusercontent.com/zakhiy/pykja/main/docs/assets/board.gif)

## How to use

### Setup

pykja needs the URL of your Vikunja API and an API token. Create a token in Vikunja under
**Settings → API Tokens**, then run:

```console
$ pykja config
Vikunja URL: vikunja.example.com
API token:
✓ Saved to /home/alice/.config/pykja/env
Connected to https://vikunja.example.com/api/v1 as alice (Vikunja v2.7.1)
```

The token is typed hidden. `https://` and `/api/v1` are added to the URL when missing. pykja checks
both against the server before saving, and saves nothing if the check fails. Run `pykja config`
again to replace an expired token; pressing Enter at a prompt keeps the current value.

The settings go to `~/.config/pykja/env` (`$XDG_CONFIG_HOME/pykja/env` if that is set), one
`KEY=VALUE` per line. As in a shell script, `#` starts a comment and values may be quoted. Environment variables override the file, which is useful in CI or for a
one-off command:

```bash
export VIKUNJA_URL="https://vikunja.example.com/api/v1"
export VIKUNJA_TOKEN="tk_..."
```

Check that the settings work, and where they come from:

```console
$ pykja status
✓ Connected to https://vikunja.example.com/api/v1 as alice (Vikunja v2.7.1)
URL and token from ~/.config/pykja/env
```

`pykja status` exits with 1 if the server can't be reached or rejects the token. Vikunja API tokens
expire, so this is the first thing to run when every command starts failing. `pykja status --json`
prints the same information as JSON.

The examples below use a project called *Website Relaunch* (ID 2) with the default To-Do, Doing,
and Done buckets.

### Listing projects

```console
$ pykja project ls
3 projects
 ID      Fav   Arc   Parent   View    Updated        Title
──────────────────────────────────────────────────────────────────────
 1       -     -     -        4       2026-12-09     Inbox
 2       ★     -     -        12      2026-12-09     Website Relaunch
 3       -     -     -        16      2026-12-09     Home
```

`View` is the ID of the project's kanban view. Use `--archived` to include archived projects and
`--json` to get the same data as JSON.

### Listing tasks

Pass one or more project IDs, or none to list tasks from every project:

```console
$ pykja task ls 2 -f
6 tasks
 ID      Proj    Bucket       Done    Due        Priority   Labels         Title
──────────────────────────────────────────────────────────────────────────────────────────────────────────
 3       ■       To-Do        -       1w         medium     docs           Write launch announcement
 2       ■       To-Do        -       5d         high       design         Design pricing page
 1       ■       To-Do        -       tomorrow   urgent     bug            Fix login redirect loop
 5       ■       Doing        -       -          low        feature        Compress hero images
 4       ■       Doing        -       3d         high       feature        Migrate blog to new CMS
 6       ■       Done         ✓       -          -          feature        Set up uptime monitoring
```

Without `-f`, `task ls` prints a JSON array of tasks. `-n` prints the same tasks grouped as
`{"projects": [{..., "buckets": [{..., "tasks": [...]}]}]}`.

Archived projects are skipped unless you pass `--archived` or name them by ID. Projects without a
kanban view are skipped too. `task ls` fetches each board in one request, in parallel; `--fresh`
additionally fetches every task on its own for complete details, which is slower on large boards.

To show a single task:

```bash
pykja task get 1
```

### Filtering

`--title` matches part of the title, `--label` can be repeated and requires all given labels, and
`--due-date` matches the start of the due date:

```console
$ pykja task ls --label bug -f
1 tasks
 ID      Proj    Bucket       Done    Due        Priority   Labels         Title
──────────────────────────────────────────────────────────────────────────────────────────────────────────
 1       ■       To-Do        -       tomorrow   urgent     bug            Fix login redirect loop
```

```bash
pykja task ls --title blog
pykja task ls --due-date 2026-12      # due any day in December 2026
```

### Moving tasks between buckets

`task move` moves a task to the next bucket. After the last bucket it wraps around to the first.

```console
$ pykja task move 1 -f
→ Task 1 moved to Doing.

$ pykja task move 1 --previous -f
→ Task 1 moved to To-Do.

$ pykja task move 2 --bucket Done -f
→ Task 2 moved to Done.
```

`--bucket` takes a bucket ID or a bucket title (case-insensitive). A moved task goes to the bottom
of its new bucket.

### Reordering tasks within a bucket

```bash
pykja task order 1 --top
pykja task order 1 --bottom
pykja task order 1 --before 3
pykja task order 1 --after 3
```

### Creating and editing tasks

```console
$ pykja task create 2 "Update privacy policy" --labels docs --priority medium --bucket Doing -f
+ Created task 9: Update privacy policy
```

Without `--bucket`, the task goes into the project's first bucket. Labels must already exist (see
[Labels](#labels)). Priorities are `low`, `medium`, `high`, `urgent`, and `DO NOW`.

`task patch` sets task fields from `key=value` pairs. `true`, `false`, `null`, and numbers are
converted, and priorities can be given by name:

```bash
pykja task patch 3 priority=high
pykja task patch 3 title="Write launch post" due_date=2026-12-20T17:00:00Z
```

Other task commands:

```bash
pykja task done 5
pykja task reopen 5
pykja task rm 5
pykja task project set 5 3                  # move task 5 to project 3, first bucket
pykja task project set 5 3 --bucket Doing   # ...or into a specific bucket
```

Vikunja ties the done state to the board's done bucket: `task done` moves the task into that bucket,
and moving a task into it marks the task done.

### Labels

```bash
pykja label ls
pykja label create bug --color ef4444
pykja label color 1 f97316
pykja task label add 3 bug
pykja task label rm 3 bug
```

### Subtasks

```bash
pykja task subtask create 2 "Draft pricing tiers"   # new task, linked under task 2
pykja task subtask add 2 7                          # link existing task 7 under task 2
pykja task subtask rm 2 7
pykja task subtask ls 2
```

New subtasks are created in the parent's bucket. If the parent is in the done bucket, the subtask
goes to the board's default bucket instead, so it doesn't start out done.

### Projects and buckets

```bash
pykja project create "Garden" --color 16a34a --parent 3
pykja project archive 4
pykja project unarchive 4
pykja project rm 4
pykja project bucket create 2 Review
```

## Using the JSON output

All read commands print JSON unless `-f` is given. `project ls` is the exception: it prints a table
unless `--json` is given. Errors and logs go to stderr, so stdout can always be parsed.

![Filtering tasks, moving a task, and summarising a board with jq](https://raw.githubusercontent.com/zakhiy/pykja/main/docs/assets/scripting.gif)

A task looks like this:

```console
$ pykja task get 1 | jq
{
  "id": 1,
  "title": "Fix login redirect loop",
  "description": "",
  "identifier": "#1",
  "priority": "urgent",
  "labels": ["bug"],
  "done": false,
  "due_date": "2026-12-10T17:00:00Z",
  "percent_done": 0,
  "related_tasks": {},
  "created": "2026-12-09T15:24:21Z",
  "updated": "2026-12-09T15:24:21Z",
  "project_id": 2,
  "project": "Website Relaunch",
  "project_color": "8b5cf6",
  "bucket_id": 7,
  "bucket": "To-Do"
}
```

HTML descriptions are converted to plain text. Use `--raw-description` with `task ls` or `task get`
to get the original HTML.

Commands that change something print an object with `"ok": true`, the name of the change, and the
result. Commands that move, reorder, or delete a task also include the task order of each affected
bucket:

```console
$ pykja task move 1 | jq '{mutation, bucket: .task.bucket, affected_buckets}'
{
  "mutation": "task.move",
  "bucket": "Doing",
  "affected_buckets": [
    { "project_id": 2, "bucket_id": 7, "title": "To-Do", "task_ids": [3, 2] },
    { "project_id": 2, "bucket_id": 8, "title": "Doing", "task_ids": [5, 4, 1] }
  ]
}
```

The `mutation` values are `task.create`, `task.patch`, `task.done`, `task.reopen`, `task.move`,
`task.order`, `task.delete`, `task.project.set`, `task.label.add`, `task.label.remove`,
`task.subtask.create`, `task.subtask.add`, `task.subtask.remove`, `project.create`,
`project.delete`, `project.archive`, `project.unarchive`, `project.bucket.create`, `label.create`,
and `label.color`. Deletes return `"deleted": {"task_id": ...}` (or `project_id`) instead of the
object. Subtask commands also return the parent's `relations`.

Some examples:

```bash
# Titles of all urgent tasks
pykja task ls | jq -r '.[] | select(.priority == "urgent") | .title'

# Number of tasks per bucket
pykja task ls 2 -n | jq -r '.projects[0].buckets[] | "\(.title): \(.tasks | length)"'

# Move every task labelled "bug" from To-Do to the next bucket
pykja task ls 2 --label bug | jq -r '.[] | select(.bucket == "To-Do") | .id' |
  xargs -n1 pykja task move
```

## Installation

pykja requires Python 3.11 or newer. It is tested against Vikunja 2.8.0.

```bash
uv tool install pykja
# or
pipx install pykja
# or
pip install pykja
```

To enable shell completion for bash, zsh, fish or PowerShell, run this once and restart the shell:

```bash
pykja --install-completion
```

`pykja --show-completion` prints the script instead, to install it by hand.

Task and bucket commands use each project's kanban view. Vikunja creates one for every new project.

## Configuration

Each setting can be an environment variable or a `KEY=VALUE` line in `~/.config/pykja/env`.
Environment variables take precedence. `pykja config` writes the first two.

| Variable | Required | Description |
| --- | --- | --- |
| `VIKUNJA_URL` | yes | API root, ending in `/api/v1`. |
| `VIKUNJA_TOKEN` | yes | Vikunja API token. |
| `PYKJA_TIMEOUT` | no | Request timeout in seconds. Default: `30`. |
| `PYKJA_LOG_LEVEL` | no | `DEBUG`, `INFO`, `WARNING`, or `ERROR`. Default: `WARNING`. `INFO` logs every write request. |
| `PYKJA_LOG_FORMAT` | no | `auto`, `console`, or `json`. Default: `auto`. |

## Development

```bash
uv sync
uv run pytest -m "not e2e"   # unit tests
uv run pytest -m e2e         # end-to-end tests, starts Vikunja 2.8.0 in Docker on port 3456
```

## See also

If you want a general-purpose Vikunja CLI, have a look at [vja](https://gitlab.com/ce72/vja). pykja is
for people who organise work on boards and want to drive them from shell scripts, automation, or LLM
tools.

## License

[MIT](https://github.com/zakhiy/pykja/blob/main/LICENSE)
