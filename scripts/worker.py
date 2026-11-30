"""Run the durable local worker. No network call occurs until an authorized job exists."""

import argparse
from pathlib import Path
import sqlite3
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from aibotmanh.api import create_app
from aibotmanh.queue import Worker
from aibotmanh.storage import initialize


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--project-id", type=int)
    args = parser.parse_args()
    app = create_app()
    initialize(app.state.db_path)
    worker = Worker(app.state.db_path)
    try:
        while True:
            try:
                result = worker.run_once(args.project_id)
            except sqlite3.OperationalError:
                if args.once:
                    raise
                time.sleep(1)
                continue
            if args.once or result["status"] != "idle":
                print(result, flush=True)
            if args.once:
                break
            if result["status"] == "idle":
                time.sleep(1)
    except KeyboardInterrupt:
        pass
