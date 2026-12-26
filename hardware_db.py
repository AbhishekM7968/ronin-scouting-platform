"""Local hardware database maintenance. Never prints scouting records or secrets."""

import argparse
from pathlib import Path
import sqlite3

from hardware_store import HardwareStore


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Back up or explicitly migrate local hardware storage."
    )
    parser.add_argument(
        "--database",
        type=Path,
        default=Path(__file__).parent / "local_data/hardware/profiles.sqlite3",
    )
    commands = parser.add_subparsers(dest="command", required=True)
    backup = commands.add_parser(
        "backup", help="Create a new consistent SQLite snapshot."
    )
    backup.add_argument("destination", type=Path)
    migrate = commands.add_parser(
        "migrate", help="Back up and mark a compatible legacy schema v1."
    )
    migrate.add_argument("--backup", required=True, type=Path)
    args = parser.parse_args(argv)
    try:
        store = HardwareStore(args.database)
        if args.command == "backup":
            store.backup(args.destination)
            print("Hardware backup created and checked.")
        else:
            changed = store.migrate(args.backup)
            print(
                "Hardware schema migrated; original data backed up."
                if changed
                else "Hardware schema is already current. No changes made."
            )
        return 0
    except (ValueError, OSError, sqlite3.Error):
        print(
            "Database operation failed. Check the local source, a new backup destination, and available disk space. No existing backup was replaced."
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
