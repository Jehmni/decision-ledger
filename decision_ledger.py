"""Record and replay synthetic parcel routes with versioned SQLite policies."""
import argparse
from contextlib import closing
import json
from pathlib import Path
import re
import sqlite3
import sys

SCHEMA = """
CREATE TABLE IF NOT EXISTS policies (
    version TEXT PRIMARY KEY NOT NULL,
    max_grams INTEGER NOT NULL CHECK(max_grams > 0)
) STRICT;
CREATE TABLE IF NOT EXISTS decisions (
    request_id TEXT PRIMARY KEY NOT NULL,
    grams INTEGER NOT NULL CHECK(grams > 0),
    version TEXT NOT NULL REFERENCES policies(version),
    applied_limit INTEGER NOT NULL,
    route TEXT NOT NULL CHECK(route IN ('locker','counter'))
) STRICT;
"""


def connect(path):
    if sqlite3.sqlite_version_info < (3, 37, 0):
        raise RuntimeError("SQLite 3.37+ is required")
    db = sqlite3.connect(path, timeout=5)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    try:
        db.executescript(SCHEMA)
        return db
    except Exception:
        db.close()
        raise


def identifier(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_.-]{1,64}", value):
        raise ValueError("Use a nonempty identifier of up to 64 characters")


def weight(value):
    if type(value) is not int or not 1 <= value <= 2**63-1:
        raise ValueError("Weight must be a positive 64-bit integer")


def route(grams, limit):
    return "locker" if grams <= limit else "counter"


def policy(db, version, limit):
    identifier(version)
    weight(limit)
    with db:
        db.execute("BEGIN IMMEDIATE")
        saved = db.execute("SELECT max_grams FROM policies WHERE version=?", (version,)).fetchone()
        if saved and saved[0] != limit:
            raise ValueError("Publish a fresh version to change an existing policy")
        if not saved:
            db.execute("INSERT INTO policies VALUES (?,?)", (version, limit))
    return {"version": version, "max_grams": limit}


def limit_for(db, version):
    row = db.execute("SELECT max_grams FROM policies WHERE version=?", (version,)).fetchone()
    if not row:
        raise ValueError("Unknown policy")
    return row[0]


def record(db, request_id, grams, version):
    identifier(request_id)
    identifier(version)
    weight(grams)
    with db:
        db.execute("BEGIN IMMEDIATE")
        old = db.execute("SELECT * FROM decisions WHERE request_id=?", (request_id,)).fetchone()
        if old:
            if (old["grams"], old["version"]) != (grams, version):
                raise ValueError("Request ID already used with different inputs")
            return dict(old)
        limit = limit_for(db, version)
        choice = route(grams, limit)
        db.execute("INSERT INTO decisions VALUES(?,?,?,?,?)",
                   (request_id, grams, version, limit, choice))
        return dict(request_id=request_id, grams=grams, version=version,
                    applied_limit=limit, route=choice)


def audit(db, proposed=None):
    with db:
        db.execute("BEGIN")
        limit = limit_for(db, proposed) if proposed is not None else None
        report = {"checked": 0, "mismatches": [], "proposed": proposed, "changes": []}
        rows = db.execute("""
            SELECT d.*, p.max_grams FROM decisions d
            LEFT JOIN policies p USING(version) ORDER BY request_id
        """)
        for row in rows:
            report["checked"] += 1
            if (row["max_grams"] != row["applied_limit"] or
                    route(row["grams"], row["applied_limit"]) != row["route"]):
                report["mismatches"].append(row["request_id"])
                continue
            if limit is not None:
                alternative = route(row["grams"], limit)
                if alternative != row["route"]:
                    report["changes"].append(dict(request_id=row["request_id"],
                                                  previous=row["route"], proposed=alternative))
        return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database", type=Path)
    actions = parser.add_subparsers(dest="action", required=True)
    add = actions.add_parser("policy")
    add.add_argument("version")
    add.add_argument("limit", type=int)
    choose = actions.add_parser("record")
    choose.add_argument("request_id")
    choose.add_argument("grams", type=int)
    choose.add_argument("version")
    check = actions.add_parser("audit")
    check.add_argument("--proposed")
    args = parser.parse_args(argv)
    try:
        if args.action != "policy" and not args.database.is_file():
            raise ValueError("Create a database with the policy command first")
        with closing(connect(args.database)) as db:
            if args.action == "policy":
                result = policy(db, args.version, args.limit)
            elif args.action == "record":
                result = record(db, args.request_id, args.grams, args.version)
            else:
                result = audit(db, args.proposed)
    except (ValueError, sqlite3.Error, RuntimeError) as exc:
        print(f"Ledger error: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2))
    return 1 if result.get("mismatches") else 0


if __name__ == "__main__":
    raise SystemExit(main())
