"""Command line: migrate, serve, create a demo, apply retention, export the API and event schemas."""

from __future__ import annotations

import argparse
import getpass
import json
import sys
from pathlib import Path

from sqlalchemy import select

from .config import BACKEND_DIR, get_settings
from .db import session_scope


def migrate(revision: str = "head") -> None:
    from alembic import command
    from alembic.config import Config

    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_DIR / "migrations"))
    command.upgrade(config, revision)


def demo(email: str, password: str) -> None:
    """Create an account with a populated demo project."""
    from .api.projects import ProjectSettings
    from .demo import create_demo_project, populate_demo
    from .models import Membership, User, Workspace
    from .security import hash_password

    if len(password) < 10:
        sys.exit("The password needs at least 10 characters")
    with session_scope() as db:
        if db.scalar(select(User).where(User.email == email.lower())):
            sys.exit(f"An account for {email} already exists")
        user = User(email=email.lower(), name=email.split("@")[0].title(), password_hash=hash_password(password))
        workspace = Workspace(name="Demo workspace", onboarding={"completed": True})
        db.add_all([user, workspace])
        db.flush()
        db.add(Membership(workspace_id=workspace.id, user_id=user.id, role="owner"))
        project = create_demo_project(db, workspace.id, user.id)
        project.settings = ProjectSettings().model_dump(mode="json")
        project_id, user_id = project.id, user.id
    print("Executing the synthetic demo runs. This takes a few seconds.")
    populate_demo(project_id, user_id)
    print(f"Done. Sign in as {email}.")


def main() -> None:
    parser = argparse.ArgumentParser(prog="agentops-server")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("migrate", help="create or update the database")
    serve = commands.add_parser("serve", help="migrate, then start the API")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8000)
    make = commands.add_parser("demo", help="create an account with a populated demo project")
    make.add_argument("--email", default="demo@example.com")
    make.add_argument("--password", help="asked for when left out")
    commands.add_parser("retention", help="apply every project's retention period now")
    schema = commands.add_parser("schemas", help="write openapi.json and event-schema.json")
    schema.add_argument("folder", type=Path)
    args = parser.parse_args()

    if args.command == "migrate":
        migrate()
    elif args.command == "serve":
        import uvicorn

        migrate()
        get_settings().resolve_secret_key()
        # One process: rate limits and background jobs live in memory.
        uvicorn.run("agentops_server.main:create_app", factory=True, host=args.host, port=args.port, access_log=False)
    elif args.command == "demo":
        migrate()
        demo(args.email, args.password or getpass.getpass("Choose a password (10 or more characters): "))
    elif args.command == "retention":
        from .main import housekeeping

        housekeeping()
    elif args.command == "schemas":
        from .events import json_schema
        from .main import create_app

        args.folder.mkdir(parents=True, exist_ok=True)
        for name, data in (("openapi.json", create_app().openapi()), ("event-schema.json", json_schema())):
            (args.folder / name).write_text(json.dumps(data, indent=2) + "\n")
            print(f"Wrote {args.folder / name}")
