"""Command-line entry point for pykja."""

import typer

from .label import label_app
from .project import project_app
from .subtask import task_subtask_app
from .task import task_app

app = typer.Typer(
    name="pykja",
    help="Command-line client for Vikunja kanban boards.",
    no_args_is_help=True,
)
app.add_typer(project_app, name="project")
app.add_typer(task_app, name="task")
app.add_typer(label_app, name="label")
task_app.add_typer(task_subtask_app, name="subtask")
