"""Consistent SQLite backup with integrity checks. Never overwrites a destination."""

import argparse
from contextlib import closing
from pathlib import Path
import sqlite3


def backup(source: Path, destination: Path):
    source, destination = source.resolve(), destination.resolve()
    if not source.is_file():
        raise FileNotFoundError("Source database must already exist")
    if source == destination:
        raise ValueError("Backup must use a different file")
    destination.parent.mkdir(parents=True, exist_ok=True)
    # Exclusive creation avoids overwriting an existing backup, even in a race.
    with destination.open("xb"):
        pass
    try:
        with closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True)) as reader:
            if reader.execute("PRAGMA page_count").fetchone()[0] == 0:
                raise ValueError("Source database is empty or uninitialized")
            with closing(sqlite3.connect(destination)) as writer:
                reader.backup(writer)
                if writer.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
                    raise ValueError("Backup integrity check failed")
                if writer.execute("PRAGMA foreign_key_check").fetchall():
                    raise ValueError("Backup foreign key check failed")
    except Exception:
        destination.unlink(missing_ok=True)  # Only the new file created above.
        raise
    return destination


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    backup(args.source, args.destination)
    print("PASS: consistent SQLite backup; integrity and foreign keys checked")
