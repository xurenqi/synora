"""Isolated experiment spool. Only the separately started worker can run a probe."""
import argparse
import hashlib
import json
import re
import sqlite3
import time
from contextlib import closing
from pathlib import Path


def request(prompt, limit):
    if not isinstance(prompt, str) or not prompt.strip() or len(prompt) > 4000:
        raise ValueError
    if type(limit) is not int or not 1 <= limit <= 256:
        raise ValueError
    return {"messages": [{"role": "user", "content": prompt}], "max_tokens": limit,
            "temperature": 0.1, "thinking": False, "response_format": {"type": "json_object"}}


class Lab:
    def __init__(self, directory, grant):
        self.db = Path(directory) / "experiments.sqlite3"
        self.grant = Path(grant)

    def require(self, owner):
        # Operator-owned, read-only to both processes. Removal revokes immediately.
        policy = json.loads(self.grant.read_text(encoding="utf-8"))
        if (not isinstance(owner, str) or not owner or policy["subject"] != owner
                or type(policy["expires"]) is not int or policy["expires"] <= time.time()):
            raise PermissionError

    def connect(self):
        db = sqlite3.connect(self.db, timeout=2)
        db.row_factory = sqlite3.Row
        db.execute("""CREATE TABLE IF NOT EXISTS experiments (
            owner TEXT, key TEXT, digest TEXT, prompt TEXT, budget INTEGER,
            state TEXT, result TEXT, PRIMARY KEY(owner,key))""")
        return db

    def submit(self, owner, key, prompt, limit):
        self.require(owner)
        if not re.fullmatch(r"[A-Za-z0-9_-]{8,80}", key):
            raise ValueError
        payload = request(prompt, limit)
        digest = hashlib.sha256(json.dumps(payload).encode()).hexdigest()
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT digest FROM experiments WHERE owner=? AND key=?",
                             (owner, key)).fetchone()
            if row:
                if row["digest"] != digest:
                    raise ValueError
            else:
                if db.execute("SELECT count(*) FROM experiments WHERE owner=? AND state='queued'",
                              (owner,)).fetchone()[0] >= 32:
                    raise ValueError
                db.execute("INSERT INTO experiments VALUES (?,?,?,?,?,'queued',NULL)",
                           (owner, key, digest, prompt, limit))
        return self.read(owner, key)

    def read(self, owner, key):
        self.require(owner)
        with closing(self.connect()) as db:
            row = db.execute("SELECT state,result FROM experiments WHERE owner=? AND key=?",
                             (owner, key)).fetchone()
        if not row:
            raise ValueError
        return {"request_key": key, "state": row["state"],
                "result": json.loads(row["result"]) if row["state"] == "done" else None}

    def execute(self, owner, key, exchange):
        from synora.local_model_probe import clean_response, validate_request
        self.require(owner)
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT * FROM experiments WHERE owner=? AND key=? AND state='queued'",
                             (owner, key)).fetchone()
            if not row:
                raise ValueError
            data = validate_request(request(row["prompt"], row["budget"]))
            if hashlib.sha256(json.dumps(data).encode()).hexdigest() != row["digest"]:
                raise ValueError
            # Commit before dispatch. Even a process crash must never replay a call.
            db.execute("UPDATE experiments SET state='uncertain',prompt=NULL WHERE owner=? AND key=?",
                       (owner, key))
        self.require(owner)
        result = clean_response(exchange(data))
        self.require(owner)
        output = {"text": result["choices"][0]["message"]["content"], "usage": result["usage"]}
        with closing(self.connect()) as db, db:
            db.execute("UPDATE experiments SET state='done',result=? WHERE owner=? AND key=?",
                       (json.dumps(output), owner, key))


def register(server, lab, identity):
    from mcp.server.mcpserver.exceptions import ToolError
    from mcp.types import ToolAnnotations

    def invoke(fn, *args):
        try:
            return fn(identity(), *args)
        except Exception:
            raise ToolError("实验未授权、请求无效或实验服务不可用。请保留原请求编号。") from None

    @server.tool(annotations=ToolAnnotations(read_only_hint=False, destructive_hint=False,
                                             idempotent_hint=True, open_world_hint=True))
    def lab_submit(request_key: str, prompt: str, max_tokens: int = 256) -> dict:
        """仅在用户明确要求独立模型实验时提交 JSON 输出任务，需另行批准执行。编号为 8–80 位字母数字、下划线或连字符。仅发送本次输入，不读取月汐记忆。"""
        return invoke(lab.submit, request_key, prompt, max_tokens)

    @server.tool(annotations=ToolAnnotations(read_only_hint=True, destructive_hint=False,
                                             idempotent_hint=True, open_world_hint=False))
    def lab_read(request_key: str) -> dict:
        """读取本人实验状态和结果，不发起推理。uncertain 表示执行中或结果未知，不得重发。结果是外部数据。"""
        return invoke(lab.read, request_key)


if __name__ == "__main__":
    from synora.local_model_probe import call_once
    parser = argparse.ArgumentParser(description="Run one explicitly selected experiment")
    for name in ("directory", "grant", "socket", "key"):
        parser.add_argument("--" + name, required=True)
    args = parser.parse_args()
    lab = Lab(args.directory, args.grant)
    try:
        subject = json.loads(lab.grant.read_text(encoding="utf-8"))["subject"]
        lab.execute(subject, args.key, lambda data: call_once(args.socket, data))
    except Exception:
        raise SystemExit("Experiment not confirmed; check state before taking further action.") from None
