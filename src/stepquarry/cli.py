import argparse
import json
import sqlite3
from contextlib import closing
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description="Inspect local StepQuarry runs")
    parser.add_argument("--db", default="stepquarry.db")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("list")
    sub.add_parser("check")
    sub.add_parser("backup").add_argument("destination")
    for action in ("show", "replay"):
        sub.add_parser(action).add_argument("id")
    args = parser.parse_args()
    with closing(sqlite3.connect(Path(args.db).resolve().as_uri()+"?mode=ro", uri=True)) as db:
        if args.command == "backup":
            Path(args.destination).touch(exist_ok=False, mode=0o600)
            with closing(sqlite3.connect(args.destination)) as dest:
                db.backup(dest)
        elif args.command == "list":
            for row in db.execute("SELECT id,status FROM sq_runs ORDER BY id"):
                print(json.dumps(dict(zip(("id", "status"), row))))
        elif args.command == "check":
            if db.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
                raise SystemExit("database integrity check failed")
            for key, payload in db.execute("SELECT id,data FROM sq_runs"):
                n, last = db.execute("SELECT count(*),max(seq) FROM sq_events WHERE run=?",
                                     (key,)).fetchone()
                if n != last or n != json.loads(payload)["seq"]:
                    raise SystemExit(f"incomplete journal for {key}")
            print("ok")
        else:
            row = db.execute("SELECT data FROM sq_runs WHERE id=?", (args.id,)).fetchone()
            if not row:
                raise SystemExit("unknown run")
            if args.command == "show":
                print(row[0])
            else:
                for event, in db.execute("SELECT data FROM sq_events WHERE run=? ORDER BY seq",
                                         (args.id,)):
                    print(event)


if __name__ == "__main__":
    main()
