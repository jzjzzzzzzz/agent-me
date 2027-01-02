#!/usr/bin/env python3
"""Run a local stdio server or issue a time-limited, OS-protected read grant."""

import argparse
import asyncio
import logging
import sqlite3
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app.mcp_access import Grant, issue, load_grant, owner_id
from app.memory import MemoryError, Store


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    add = commands.add_parser(
        "grant", help="Create a new grant; never modifies the database"
    )
    add.add_argument("--workspace", type=Path, required=True)
    add.add_argument("--client", required=True, help="Unique lowercase client label")
    add.add_argument(
        "--scope", action="append", choices=["memory", "decisions"], required=True
    )
    add.add_argument("--hours", type=int, default=8, help="Lifetime: 1 to 168 hours")
    add.add_argument(
        "--project-id", help="Restrict to one confirmed project; no global fallback"
    )
    start = commands.add_parser(
        "serve", help="Run stdio; choose a grant or isolated demo"
    )
    source = start.add_mutually_exclusive_group(required=True)
    source.add_argument("--grant", type=Path, help="Absolute path printed by grant")
    source.add_argument("--demo", choices=["en", "zh"], help="Fictional journal only")
    args = parser.parse_args()
    if args.command == "grant":
        print(
            issue(args.workspace, args.client, args.scope, args.project_id, args.hours)
        )
        return

    # Keep protocol messages on stdout and private arguments out of SDK diagnostics.
    logging.disable(logging.CRITICAL)
    from app.mcp_server import Access, serve

    if args.grant:
        grant = load_grant(args.grant)
        asyncio.run(serve(Access(args.grant.parent.parent, grant, args.grant)))
    else:
        from twin_demo import seed

        with TemporaryDirectory() as directory:
            store = Store(directory)
            seed(store, args.demo)
            with store.connect() as db:
                grant = Grant(
                    client="demo",
                    instance="0" * 32,
                    owner=owner_id(db),
                    scopes=frozenset({"memory", "decisions"}),
                    expires=datetime.now(UTC) + timedelta(hours=8),
                )
            asyncio.run(serve(Access(Path(directory), grant, None)))


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
    except ImportError:
        sys.exit("Install the locked backend with --extra mcp.")
    except (OSError, ValueError, RuntimeError, sqlite3.Error, MemoryError):
        sys.exit(
            "Agent-Me unavailable. Check the workspace, grant permissions and expiry."
        )
