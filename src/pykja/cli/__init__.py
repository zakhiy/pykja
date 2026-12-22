"""Command-line entry point for pykja."""

from importlib.metadata import version
from typing import Annotated

import typer

from . import config as config_cli
from ._shared import RootGroup, make_app
from . import status as status_cli
from .label import label_app
from .project import project_app
from .subtask import task_subtask_app
from .task import task_app

app = make_app(
    name="pykja",
    help="Command-line client for Vikunja kanban boards.",
    no_args_is_help=True,
    cls=RootGroup,
)
app.add_typer(task_app, name="task")
app.add_typer(project_app, name="project")
app.add_typer(label_app, name="label")
task_app.add_typer(task_subtask_app, name="subtask")
app.command("status")(status_cli.status)
app.command("config")(config_cli.config)


def _print_version(value: bool) -> None:
    if value:
        print(f"pykja {version('pykja')}")
        raise typer.Exit()


@app.callback()
def main(
    _version: Annotated[
        bool,
        typer.Option(
            "--version",
            callback=_print_version,
            is_eager=True,
            help="Show the version and exit.",
        ),
    ] = False,
) -> None:
    """Command-line client for Vikunja kanban boards."""
