from datetime import datetime, timezone
from rich import box
from rich.console import Console
from rich.table import Table
from rich.text import Text

console = Console()

PRIORITY_COLORS = {
    "low": "cyan",
    "medium": "yellow",
    "high": "orange1",
    "urgent": "red",
    "DO NOW": "bold red",
}

MAX_BUCKET = 10
MAX_LABELS = 12
MIN_TITLE = 20

# Widths of the fixed columns, in order: ID, Proj, Bucket, Done, Due, Priority.
FIXED_WIDTHS = (5, 4, MAX_BUCKET, 4, 8, 8)


def _due_date_label(due: str) -> str:
    if not due:
        return "[dim]-[/dim]"
    try:
        dt = datetime.fromisoformat(due.replace("Z", "+00:00"))
        now = datetime.now(timezone.utc)
        diff = dt - now
        if diff.days < 0:
            return "[red]overdue[/red]"
        if diff.days == 0:
            return "[yellow]today[/yellow]"
        if diff.days == 1:
            return "[yellow]tomorrow[/yellow]"
        if diff.days < 7:
            return f"[dim]{diff.days}d[/dim]"
        if diff.days < 30:
            weeks = diff.days // 7
            return f"[dim]{weeks}w[/dim]"
        return dt.strftime("%b %d")
    except (TypeError, ValueError):
        return "[dim]-[/dim]"


def _remaining_width(widths) -> int:
    """Width left for one more column after `widths`.

    Every column gets one cell of padding on each side except at the outer
    edges, and SIMPLE_HEAD puts a one-cell separator between columns.
    """
    columns = len(widths) + 1
    return console.width - sum(widths) - 3 * (columns - 1)


def render_tasks(tasks: list[dict]) -> None:
    if not tasks:
        console.print("[dim]No tasks.[/dim]")
        return
    # The title gets whatever width the other columns leave. On narrow
    # terminals the labels column is dropped before the title gets too short.
    title_width = _remaining_width([*FIXED_WIDTHS, MAX_LABELS])
    show_labels = title_width >= MIN_TITLE
    if not show_labels:
        title_width = _remaining_width(FIXED_WIDTHS)
    title_width = max(title_width, MIN_TITLE)

    t = Table(box=box.SIMPLE_HEAD, show_edge=False, pad_edge=False)
    for name, width in zip(("ID", "Proj", "Bucket", "Done", "Due", "Priority"), FIXED_WIDTHS):
        t.add_column(name, style="dim" if name == "ID" else None, no_wrap=True, width=width)
    if show_labels:
        t.add_column("Labels", style="dim", width=MAX_LABELS)
    t.add_column("Title", no_wrap=True, overflow="ellipsis", max_width=title_width)
    for task in tasks:
        pri = task.get("priority", "")
        color = PRIORITY_COLORS.get(pri, "")
        color_open = f"[{color}]" if color else ""
        color_close = f"[/{color}]" if color else ""

        pcolor = task.get("project_color", "")
        proj = f"[#{pcolor}]■[/#{pcolor}]" if pcolor else "[dim]■[/dim]"

        done = task.get("done", False)
        pct = task.get("percent_done")
        if done:
            done_str = "[green]✓[/green]"
        elif pct:
            done_str = f"{int(pct * 100)}%"
        else:
            done_str = "[dim]-[/dim]"

        due = _due_date_label(task.get("due_date", ""))
        labels = task.get("labels") or []
        more = f" +{len(labels) - 3}" if len(labels) > 3 else ""
        labels_str = ", ".join(labels[:3])
        if len(labels_str) + len(more) > MAX_LABELS:
            labels_str = labels_str[: MAX_LABELS - len(more) - 1] + "…"
        labels_str += more

        bucket = task.get("bucket") or ""
        if len(bucket) > MAX_BUCKET:
            bucket = bucket[: MAX_BUCKET - 1] + "…"

        row = [
            str(task.get("id", "")),
            proj,
            bucket or "[dim]-[/dim]",
            done_str,
            due,
            f"{color_open}{pri}{color_close}" if color else "[dim]-[/dim]",
        ]
        if show_labels:
            row.append(labels_str or "[dim]-[/dim]")
        row.append(Text(task.get("title", "")))
        t.add_row(*row)
    console.print(t)


def render_projects(projects: list[dict]) -> None:
    if not projects:
        console.print("[dim]No projects.[/dim]")
        return

    t = Table(box=box.SIMPLE_HEAD, show_edge=False)
    t.add_column("ID", style="dim", no_wrap=True, width=5)
    t.add_column("Fav", no_wrap=True, width=3)
    t.add_column("Arc", no_wrap=True, width=3)
    t.add_column("Parent", no_wrap=True, width=6)
    t.add_column("View", no_wrap=True, width=5)
    t.add_column("Updated", no_wrap=True, width=12)
    t.add_column("Title")

    for project in projects:
        updated = project.get("updated") or ""
        try:
            updated = datetime.fromisoformat(updated.replace("Z", "+00:00")).strftime(
                "%Y-%m-%d"
            )
        except (TypeError, ValueError):
            updated = "-"

        t.add_row(
            str(project.get("id", "")),
            "[green]★[/green]" if project.get("is_favorite") else "[dim]-[/dim]",
            "[yellow]A[/yellow]" if project.get("is_archived") else "[dim]-[/dim]",
            str(project.get("parent_project_id") or "-"),
            str(project.get("view_id") or "-"),
            updated,
            project.get("title", ""),
        )

    console.print(t)
