# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses
[Semantic Versioning](https://semver.org/).

## [0.2.0] - 2026-12-23

### Added

- `status` command: checks `VIKUNJA_URL` and `VIKUNJA_TOKEN` and prints the server version
  and the user the token belongs to. Exits with 1 on failure. `--json` for scripts.
- `config` command: asks for the Vikunja URL and API token, checks them against the server,
  and saves them to the config file. Warns when an environment variable overrides the saved value.
- Settings are read from `~/.config/pykja/env` (`$XDG_CONFIG_HOME/pykja/env`), one `KEY=VALUE`
  per line, with shell-style comments and quotes. Environment variables override the file.

### Changed

- Errors for a rejected token (HTTP 401) now say to check `VIKUNJA_TOKEN`, which may have
  expired or been revoked.
- `status` shows whether the URL and token came from the environment or the config file.
- Errors for an unset `VIKUNJA_URL` or `VIKUNJA_TOKEN` suggest running `pykja config`.
- `--help` and usage errors are plain text, like most command-line tools, instead of Rich panels.
- `pykja --help` lists `task`, `project` and `label` first and no longer shows the shell completion
  options. `--install-completion` and `--show-completion` still work and are described in the README.

### Fixed

- `task ls -f` fits the terminal width: the title column takes the remaining space
  and the labels column is hidden below about 90 columns, instead of every column
  being truncated on an 80-column terminal. Titles containing square brackets are
  shown as typed.
- `task create` no longer saves the due date a second time, and `--no-context`
  output includes the labels that were just added.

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
