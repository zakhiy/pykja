import io
from datetime import datetime, timedelta, timezone

from rich.console import Console

from pykja import render
from pykja.render import _due_date_label, render_tasks


def test_due_date_label_empty():
    assert _due_date_label("") == "[dim]-[/dim]"
    assert _due_date_label(None) == "[dim]-[/dim]"


def test_due_date_label_invalid():
    assert _due_date_label("invalid-date") == "[dim]-[/dim]"


def test_due_date_label_deltas():
    now = datetime.now(timezone.utc)
    
    # Overdue
    overdue = (now - timedelta(days=2)).isoformat()
    assert _due_date_label(overdue) == "[red]overdue[/red]"
    
    # Today
    today = (now + timedelta(hours=2)).isoformat()
    assert _due_date_label(today) == "[yellow]today[/yellow]"
    
    # Tomorrow
    tomorrow = (now + timedelta(hours=26)).isoformat()
    assert _due_date_label(tomorrow) == "[yellow]tomorrow[/yellow]"
    
    # Next few days (e.g. 3 days from now)
    three_days = (now + timedelta(days=3, hours=2)).isoformat()
    assert _due_date_label(three_days) == "[dim]3d[/dim]"
    
    # Weeks (e.g. 14 days from now is 2 weeks)
    two_weeks = (now + timedelta(days=15)).isoformat()
    assert _due_date_label(two_weeks) == "[dim]2w[/dim]"

    # Months (e.g. 40 days from now shows Month Date format)
    far_future = (now + timedelta(days=40))
    expected = far_future.strftime("%b %d")
    assert _due_date_label(far_future.isoformat()) == expected



def _render_to_text(monkeypatch, tasks):
    out = io.StringIO()
    monkeypatch.setattr(render, "console", Console(file=out, width=140, color_system=None))
    render_tasks(tasks)
    return out.getvalue()


def test_render_tasks_shows_bucket_column(monkeypatch):
    text = _render_to_text(monkeypatch, [{"id": 1, "title": "Ship it", "bucket": "Doing"}])

    assert "Bucket" in text
    assert "Doing" in text


def test_render_tasks_truncates_long_bucket_titles(monkeypatch):
    text = _render_to_text(
        monkeypatch, [{"id": 1, "title": "Ship it", "bucket": "Waiting for review"}]
    )

    assert "Waiting f…" in text
    assert "Waiting for review" not in text


def test_render_tasks_hides_zero_progress(monkeypatch):
    text = _render_to_text(
        monkeypatch,
        [
            {"id": 1, "title": "Open", "bucket": "To-Do", "percent_done": 0},
            {"id": 2, "title": "Halfway", "bucket": "Doing", "percent_done": 0.5},
        ],
    )

    assert "0%" not in text.replace("50%", "")
    assert "50%" in text


def _render_at(monkeypatch, width, tasks):
    out = io.StringIO()
    monkeypatch.setattr(render, "console", Console(file=out, width=width, color_system=None))
    render_tasks(tasks)
    return out.getvalue()


LONG_TASK = {
    "id": 1337,
    "title": "Fix login redirect loop after password reset on mobile",
    "bucket": "Doing",
    "priority": "urgent",
    "labels": ["bug", "auth"],
}


def test_render_tasks_fits_80_columns(monkeypatch):
    text = _render_at(monkeypatch, 80, [LONG_TASK])
    header = text.splitlines()[0].split()

    assert header == ["ID", "Proj", "Bucket", "Done", "Due", "Priority", "Title"]
    assert all(len(line) <= 80 for line in text.splitlines())
    assert "Fix login redirect" in text


def test_render_tasks_shows_labels_when_wide_enough(monkeypatch):
    text = _render_at(monkeypatch, 100, [LONG_TASK])

    assert "Labels" in text.splitlines()[0]
    assert "bug, auth" in text
    assert all(len(line) <= 100 for line in text.splitlines())


def test_render_tasks_shows_full_title_on_wide_terminals(monkeypatch):
    text = _render_at(monkeypatch, 140, [LONG_TASK])

    assert LONG_TASK["title"] in text


def test_render_tasks_keeps_brackets_in_titles(monkeypatch):
    text = _render_at(monkeypatch, 140, [{"id": 1, "title": "[draft] release notes"}])

    assert "[draft] release notes" in text


def test_render_tasks_keeps_label_count_on_one_line(monkeypatch):
    task = {"id": 1, "title": "Many labels", "labels": ["docs", "release", "web", "x"]}
    lines = _render_at(monkeypatch, 140, [task]).splitlines()

    assert len(lines) == 3
    assert "+1" in lines[2]
