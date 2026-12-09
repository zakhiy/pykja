# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses
[Semantic Versioning](https://semver.org/).

## [0.1.0] - 2026-12-09

First public release.

### Added

- `project` commands: list, create, delete, archive/unarchive, and kanban bucket creation.
- `task` commands: list (flat, nested, or table, filtered by title, label, or due date), get,
  create, patch, done/reopen, delete.
- Kanban operations: move tasks between buckets (next, previous, or by ID/title),
  reorder within a bucket (`--top`, `--bottom`, `--before`, `--after`), and move to
  another project.
- Labels: list, create, recolor, and add/remove on tasks.
- Subtasks: list, create, link, and unlink.
- JSON output for every command that changes something, including the new task order of affected buckets.
- `pykja --version`.
- Tested against Vikunja 2.8.0 on Python 3.11–3.14.
