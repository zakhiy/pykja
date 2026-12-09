import html
import re

from .config import PRIORITY_LABELS
from .models import Bucket, LabelInfo, Project, Task

EMPTY_DATE = "0001-01-01T00:00:00Z"


def normalize_labels(raw_labels: list[dict]) -> dict[str, LabelInfo]:
    return {
        label["title"].lower(): {
            "id": label["id"],
            "title": label["title"],
        }
        for label in raw_labels
        if (
            isinstance(label, dict)
            and isinstance(label.get("id"), int)
            and isinstance(label.get("title"), str)
            and label["title"]
        )
    }


def get_kanban_view_id(raw_project: dict) -> int | None:
    for view in raw_project.get("views") or []:
        if (
            isinstance(view, dict)
            and isinstance(view.get("id"), int)
            and view.get("view_kind") == "kanban"
        ):
            return view["id"]
    return None


def normalize_due_date(value: str | None) -> str | None:
    if value in (None, EMPTY_DATE):
        return None
    return value


def normalize_task_labels(raw_labels: list[dict]) -> list[str]:
    return list(
        {
            label["title"].lower(): label["title"]
            for label in raw_labels
            if (
                isinstance(label, dict)
                and isinstance(label.get("title"), str)
                and label["title"]
            )
        }.values()
    )


def normalize_description(value: str | None) -> str:
    if not value:
        return ""

    text = value
    replacements = {
        r"<br\s*/?>": "\n",
        r"</p\s*>": "\n\n",
        r"<p\b[^>]*>": "",
        r"</li\s*>": "\n",
        r"<li\b[^>]*>": "- ",
        r"</?(ul|ol)\b[^>]*>": "\n",
    }
    for pattern, replacement in replacements.items():
        text = re.sub(pattern, replacement, text, flags=re.IGNORECASE)

    text = re.sub(r"<[^>]+>", "", text)
    text = html.unescape(text)
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r" *\n *", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)

    lines = [line.strip() for line in text.split("\n")]
    compact_lines: list[str] = []
    previous_blank = False
    for line in lines:
        if not line:
            if not previous_blank and compact_lines:
                compact_lines.append("")
            previous_blank = True
            continue
        compact_lines.append(line)
        previous_blank = False

    normalized = "\n".join(compact_lines).strip()
    normalized = re.sub(r"(?m)(^- .*?)\n\n(?=- )", r"\1\n", normalized)
    return normalized


def normalize_related_tasks(raw_related: object) -> dict[str, list[dict]]:
    """Reduce Vikunja's related task objects to {kind: [{id, title, done}]}."""
    if not isinstance(raw_related, dict):
        return {}
    related: dict[str, list[dict]] = {}
    for kind, items in raw_related.items():
        if not isinstance(items, list):
            continue
        related[kind] = [
            {
                "id": item["id"],
                "title": item.get("title", ""),
                "done": item.get("done", False),
            }
            for item in items
            if isinstance(item, dict) and isinstance(item.get("id"), int)
        ]
    return related


def build_task(raw_task: dict, *, normalize_html_description: bool = True) -> Task:
    task_id = raw_task["id"]
    if not isinstance(task_id, int):
        raise TypeError("Task id must be an int")

    description = raw_task.get("description") or ""
    if normalize_html_description:
        description = normalize_description(description)

    return {
        "id": task_id,
        "title": raw_task.get("title", "Untitled"),
        "description": description,
        "identifier": raw_task.get("identifier", ""),
        "priority": PRIORITY_LABELS.get(raw_task.get("priority", 0), ""),
        "labels": normalize_task_labels(raw_task.get("labels") or []),
        "done": raw_task.get("done", False),
        "due_date": normalize_due_date(raw_task.get("due_date")),
        "percent_done": raw_task.get("percent_done")
        if "percent_done" in raw_task
        else None,
        "related_tasks": normalize_related_tasks(raw_task.get("related_tasks")),
        "created": raw_task.get("created"),
        "updated": raw_task.get("updated"),
    }


def build_bucket(raw_bucket: dict, *, normalize_html_description: bool = True) -> Bucket:
    tasks = [
        build_task(raw_task, normalize_html_description=normalize_html_description)
        for raw_task in (raw_bucket.get("tasks") or [])
        if isinstance(raw_task, dict) and isinstance(raw_task.get("id"), int)
    ]

    return {
        "id": raw_bucket["id"],
        "title": raw_bucket.get("title", ""),
        "tasks": tasks,
    }


def build_project(
    raw_project: dict,
    raw_buckets: list[dict],
    *,
    normalize_task_descriptions: bool = True,
) -> Project:
    buckets = [
        build_bucket(
            raw_bucket, normalize_html_description=normalize_task_descriptions
        )
        for raw_bucket in raw_buckets
        if isinstance(raw_bucket, dict) and raw_bucket.get("id") is not None
    ]

    return {
        "id": raw_project["id"],
        "title": raw_project.get("title", "Unknown"),
        "color": raw_project.get("hex_color", ""),
        "identifier": raw_project.get("identifier", ""),
        "description": normalize_description(raw_project.get("description")),
        "created": raw_project.get("created"),
        "updated": raw_project.get("updated"),
        "is_archived": raw_project.get("is_archived", False),
        "is_favorite": raw_project.get("is_favorite", False),
        "parent_project_id": raw_project.get("parent_project_id"),
        "position": raw_project.get("position"),
        "buckets": buckets,
    }
