"""Conservative offline source-change screen; never authorizes a release."""
import argparse
import ast
import hashlib
import json
import re
import subprocess

DDL = re.compile(r"\b(?:create|alter|drop|reindex)\s+(?:table|virtual|unique|index|trigger|view)\b|\bpragma\s+(?:user_version|application_id)\b", re.I)
NOTE = "docs/schema-change-review.json"


def schema_module(source):
    if source is None:
        return None
    tree = ast.parse(source)
    if not any(isinstance(n, ast.Constant) and isinstance(n.value, str) and DDL.search(n.value) for n in ast.walk(tree)):
        return None
    return hashlib.sha256(ast.dump(tree, include_attributes=False).encode()).hexdigest()


def review(changes, note=None):
    relevant = {}
    for path, (before, after) in sorted(changes.items()):
        a, b = schema_module(before), schema_module(after)
        if a != b:
            relevant[path] = [a, b]
    digest = hashlib.sha256(json.dumps(relevant, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    acknowledged = (isinstance(note, dict) and set(note) == {"change_digest", "assessment", "reason"}
                    and note["change_digest"] == digest
                    and note["assessment"] in ("migration_review_required", "no_schema_migration_expected")
                    and isinstance(note["reason"], str) and bool(note["reason"].strip()))
    status = "no_detected_schema_source_change" if not relevant else ("review_recorded" if acknowledged else "review_required")
    return {"status": status, "changed_modules": relevant, "change_digest": digest, "release_authorized": False}


def git(*args):
    return subprocess.check_output(["git", *args])


def inspect(base, head):
    for rev in (base, head):
        if not re.fullmatch(r"[0-9a-f]{40}", rev) or git("rev-parse", "--verify", rev + "^{commit}").decode().strip() != rev:
            raise ValueError("full Git commit IDs required")
    def paths(rev):
        return set(git("ls-tree", "-r", "--name-only", "-z", rev).decode().split("\0"))
    old, new = paths(base), paths(head)
    def source(rev, available, path):
        return git("show", rev + ":" + path).decode("utf-8") if path in available else None
    changed = git("diff", "--no-renames", "--name-only", "-z", base, head, "--", "synora/").decode().split("\0")
    changes = {p: (source(base, old, p), source(head, new, p)) for p in changed if p.startswith("synora/") and p.endswith(".py")}
    raw = source(head, new, NOTE)
    note = json.loads(raw) if raw is not None else None
    return review(changes, note)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("base")
    p.add_argument("head")
    a = p.parse_args(argv)
    try:
        report = inspect(a.base, a.head)
    except (ValueError, SyntaxError, OSError, subprocess.CalledProcessError):
        print(json.dumps({"status": "invalid_review_input", "release_authorized": False}))
        return 2
    print(json.dumps(report, sort_keys=True))
    return 2 if report["status"] == "review_required" else 0


if __name__ == "__main__":
    raise SystemExit(main())
