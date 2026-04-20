from typing import TypedDict


class LabelInfo(TypedDict):
    id: int
    title: str


class Task(TypedDict):
    id: int
    title: str
    identifier: str
    priority: str
    labels: list[str]
    done: bool
    due_date: str | None
    percent_done: float | None
    related_tasks: dict


class Bucket(TypedDict):
    id: int
    title: str
    tasks: list[Task]


class Project(TypedDict):
    id: int
    title: str
    color: str
    identifier: str
    description: str
    created: str | None
    updated: str | None
    is_archived: bool
    is_favorite: bool
    parent_project_id: int | None
    position: float | None
    buckets: list[Bucket]
