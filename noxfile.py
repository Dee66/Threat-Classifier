"""Nox automation sessions for the Threat Classifier project."""

from __future__ import annotations

from argparse import ArgumentParser
from pathlib import Path

import nox  # type: ignore[import-not-found]

PROJECT_ROOT = Path(__file__).parent
DEFAULT_LOCATIONS = tuple(
    str(path)
    for path in (PROJECT_ROOT / "src", PROJECT_ROOT / "scripts", PROJECT_ROOT / "tests")
    if path.exists()
)

nox.options.sessions = ["lint", "tests", "format", "package", "deploy"]
nox.options.reuse_existing_virtualenvs = True
nox.options.default_venv_backend = "none"


def _poetry(session: nox.Session, *args: str) -> None:
    session.run("poetry", "run", *args, external=True)


@nox.session
def lint(session: nox.Session) -> None:
    """Run Ruff to enforce style and catch common issues."""
    locations = DEFAULT_LOCATIONS or (str(PROJECT_ROOT / "src"),)
    _poetry(session, "ruff", "check", *locations)


@nox.session
def format(session: nox.Session) -> None:
    """Check code formatting with Black."""
    locations = DEFAULT_LOCATIONS or (str(PROJECT_ROOT / "src"),)
    _poetry(session, "black", "--check", *locations)


@nox.session
def tests(session: nox.Session) -> None:
    """Execute the pytest suite."""
    _poetry(session, "pytest")


@nox.session
def package(session: nox.Session) -> None:
    """Build distributable artifacts via Poetry."""
    session.run("poetry", "build", external=True)


@nox.session
def deploy(session: nox.Session) -> None:
    """Package artifacts and synthesize the CDK app with guardrails."""

    args = list(session.posargs)
    command = "deploy"
    if args and args[0] in {"deploy", "destroy"}:
        command = args.pop(0)

    session.log(
        "Running deployment workflow command '%s' with args: %s",
        command,
        args or "<none>",
    )

    _poetry(
        session,
        "python",
        str(PROJECT_ROOT / "scripts" / "deployment_workflow.py"),
        command,
        *args,
    )


@nox.session
def teardown(session: nox.Session) -> None:
    """Dry-run the CDK destroy workflow; requires explicit --execute."""

    parser = ArgumentParser(prog="nox -s teardown", add_help=False)
    parser.add_argument("--env", dest="env", required=True)
    parser.add_argument("--execute", action="store_true")

    try:
        args = parser.parse_args(session.posargs)
    except SystemExit as exc:  # pragma: no cover - nox exits on parse failure
        session.error(f"Invalid arguments for teardown session (code {exc.code}). Use --env <name> [--execute].")

    command = [
        "python",
        str(PROJECT_ROOT / "scripts" / "deployment_workflow.py"),
        "destroy",
        "--env",
        args.env,
    ]

    if args.execute:
        command.append("--execute")

    _poetry(session, *command)
