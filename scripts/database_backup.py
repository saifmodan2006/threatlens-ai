"""Back up the Compose PostgreSQL database or verify a restore into a new database."""

import argparse
import re
import subprocess
from pathlib import Path


def compose(args, **kwargs):
    return subprocess.run(["docker", "compose", "exec", "-T", "postgres", *args], check=True, **kwargs)


def backup(destination):
    destination.parent.mkdir(parents=True, exist_ok=True)
    with destination.open("xb") as archive:
        try:
            compose(["pg_dump", "-U", "threatlens", "-Fc", "threatlens"], stdout=archive)
        except (OSError, subprocess.CalledProcessError):
            archive.close()
            destination.unlink()
            raise
    with destination.open("rb") as archive:
        compose(["pg_restore", "--list"], stdin=archive, stdout=subprocess.DEVNULL)


def restore(source, database):
    if not re.fullmatch(r"restore_[a-z0-9_]{1,48}", database):
        raise ValueError("Restore into a new database named restore_<identifier>")
    with source.open("rb") as archive:
        compose(["pg_restore", "--list"], stdin=archive, stdout=subprocess.DEVNULL)
    compose(["createdb", "-U", "threatlens", "-T", "template0", database])
    with source.open("rb") as archive:
        compose(["pg_restore", "-U", "threatlens", "-d", database, "--no-owner", "--no-privileges",
                 "--exit-on-error", "--single-transaction"], stdin=archive)
    compose(["psql", "-U", "threatlens", "-d", database, "-v", "ON_ERROR_STOP=1", "-c",
             "SELECT version_num FROM alembic_version; SELECT count(*) FROM security_events;"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    subcommands = parser.add_subparsers(dest="command", required=True)
    subcommands.add_parser("backup").add_argument("destination", type=Path)
    recovery = subcommands.add_parser("restore")
    recovery.add_argument("source", type=Path)
    recovery.add_argument("database")
    args = parser.parse_args()
    if args.command == "backup":
        backup(args.destination)
    else:
        restore(args.source, args.database)
