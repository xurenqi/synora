"""Offline SQLite schema comparison. Never deploys or authorizes a release."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import sqlite3
from contextlib import closing

DATABASES = ("public", "private", "deepseek_receipts", "qwen_receipts")


def fingerprint(path):
    path = Path(path)
    if not path.is_file() or path.is_symlink():
        raise ValueError("missing or linked snapshot")
    if any(Path(str(path) + suffix).exists() for suffix in ("-wal", "-shm", "-journal")):
        raise ValueError("snapshot must be closed, without SQLite sidecars")
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
        db.execute("PRAGMA query_only=ON")
        if db.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
            raise ValueError("snapshot integrity check failed")
        schema = db.execute("SELECT type,name,tbl_name,sql FROM sqlite_schema ORDER BY type,name,tbl_name").fetchall()
        data = [db.execute("PRAGMA user_version").fetchone()[0],
                db.execute("PRAGMA application_id").fetchone()[0], schema]
    return hashlib.sha256(json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()


def compare(old, candidate, old_version, new_version, declaration):
    """Compare closed offline copies; a match is not runtime compatibility proof."""
    if not all(isinstance(v, str) and re.fullmatch(r"[0-9a-f]{40}", v) for v in (old_version, new_version)):
        raise ValueError("full Git commit IDs required")
    if old_version == new_version:
        raise ValueError("distinct release versions required")
    if Path(old).resolve() == Path(candidate).resolve():
        raise ValueError("distinct snapshot directories required")
    if not isinstance(declaration, dict) or set(declaration) != {"from", "to", "databases"}:
        raise ValueError("invalid declaration")
    if (declaration["from"], declaration["to"]) != (old_version, new_version):
        raise ValueError("declaration version mismatch")
    entries = declaration["databases"]
    if not isinstance(entries, dict) or set(entries) != set(DATABASES):
        raise ValueError("all four database contracts required")
    results = {}
    for name in DATABASES:
        before = fingerprint(Path(old) / (name + ".db"))
        after = fingerprint(Path(candidate) / (name + ".db"))
        entry = entries[name]
        if not isinstance(entry, dict) or set(entry) != {"before", "after", "migration"}:
            raise ValueError("invalid database contract: " + name)
        changed = before != after
        migration = entry["migration"]
        valid_migration = isinstance(migration, str) and bool(migration.strip())
        if (entry["before"], entry["after"]) != (before, after):
            state = "fingerprint_mismatch"
        elif changed and not valid_migration:
            state = "undeclared_change"
        elif changed:
            state = "migration_review_required"
        elif migration is not None:
            state = "unexpected_migration"
        else:
            state = "schema_match"
        results[name] = {"before": before, "after": after, "state": state}
    states = {x["state"] for x in results.values()}
    if states - {"schema_match", "migration_review_required"}:
        status = "blocked"
    elif "migration_review_required" in states:
        status = "migration_review_required"
    else:
        status = "schema_match_only"
    return {"status": status, "databases": results, "release_authorized": False}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("old", help="closed offline snapshot directory")
    parser.add_argument("candidate", help="closed offline candidate snapshot directory")
    parser.add_argument("old_version")
    parser.add_argument("new_version")
    parser.add_argument("declaration", type=Path)
    args = parser.parse_args(argv)
    try:
        report = compare(args.old, args.candidate, args.old_version, args.new_version,
                         json.loads(args.declaration.read_text(encoding="utf-8")))
    except (ValueError, OSError, sqlite3.Error):
        print(json.dumps({"status": "blocked", "reason": "invalid snapshot or declaration", "release_authorized": False}))
        return 2
    print(json.dumps(report, sort_keys=True))
    return 0 if report["status"] == "schema_match_only" else 2


if __name__ == "__main__":
    raise SystemExit(main())
