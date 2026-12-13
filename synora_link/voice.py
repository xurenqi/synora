"""Owner-bound, short-lived mobile playback over the existing Access route."""
import hashlib
import json
import re
import secrets
import socket
import time
from pathlib import Path
from urllib.parse import parse_qs

import jwt

ROOT = Path("/var/lib/mio-voice")
SOCKET = "/run/mio-voice.sock"
ORIGIN = "https://link-mcp.clemio.top/mcp"
TTL = 900


def file_id(verified, job):
    # Only use an assertion already verified by the Link Access gate.
    if not re.fullmatch("[0-9a-f]{40}", job):
        raise ValueError
    email = jwt.decode(verified, options={"verify_signature": False})["email"].casefold()
    return hashlib.sha256((email + ":" + job).encode()).hexdigest()[:40]


def state(verified, job):
    base = ROOT / file_id(verified, job)
    for suffix, name in [(".wav", "ready"), (".fail", "failed"), (".wait", "processing")]:
        path = base.with_suffix(suffix)
        try:
            age = time.time() - path.stat().st_mtime
        except FileNotFoundError:
            continue
        if 0 <= age < TTL:
            return name, path
    return "missing", None


def register(server, identity):
    from mcp.server.mcpserver.exceptions import ToolError
    from mcp.types import ToolAnnotations

    @server.tool(annotations=ToolAnnotations(read_only_hint=False, destructive_hint=False,
                                             idempotent_hint=False, open_world_hint=False))
    def voice_say(text: str) -> dict:
        """用户想听星澪声音时合成一句中文，1–60字，只传要说的台词。把 playback_url 作为可点击链接交给用户，网页会等待合成。不要重复提交。不发送月汐消息，不调用实验模型。"""
        if not 1 <= len(text.strip()) <= 60 or not re.search(r"[\u3400-\u9fff]", text):
            raise ToolError("请使用含中文的短句，最多60字。")
        job = secrets.token_hex(20)
        try:
            key = file_id(identity(), job)
            with socket.socket(socket.AF_UNIX) as sock:
                sock.settimeout(4)
                sock.connect(SOCKET)
                sock.sendall(json.dumps({"key": key, "text": text.strip()},
                                        ensure_ascii=False).encode() + b"\n")
                with sock.makefile("rb") as reader:
                    result = reader.read(64)
            if result != key.encode():
                raise RuntimeError
        except Exception:
            raise ToolError("语音服务忙或暂不可用，请稍后再试。") from None
        return {"voice_id": job, "playback_url": ORIGIN + "?voice=" + job,
                "state": "processing", "valid_minutes": 15}

    @server.tool(annotations=ToolAnnotations(read_only_hint=True, destructive_hint=False,
                                             idempotent_hint=True, open_world_hint=False))
    def voice_status(voice_id: str) -> dict:
        """只查询本账户星澪语音状态。ready 时返回手机播放链接，missing 表示不存在或已过期。"""
        try:
            status, _ = state(identity(), voice_id)
        except Exception:
            raise ToolError("语音编号无效或未授权。") from None
        return {"state": status, "playback_url": ORIGIN + "?voice=" + voice_id
                if status in ("processing", "ready") else None}


async def playback(scope, receive, send, verified):
    from starlette.responses import FileResponse, HTMLResponse, Response
    headers = {"Cache-Control": "private, no-store", "Referrer-Policy": "no-referrer",
               "X-Content-Type-Options": "nosniff", "X-Frame-Options": "DENY",
               "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; media-src 'self'"}
    response = Response(status_code=404, headers=headers)
    try:
        params = parse_qs(scope["query_string"].decode("ascii"), max_num_fields=2)
        job, = params["voice"]
        status, path = state(verified, job)
        if params.get("audio") == ["1"] and status == "ready":
            response = FileResponse(path, media_type="audio/wav", headers=headers)
        elif "audio" not in params and status != "missing":
            refresh = '<meta http-equiv="refresh" content="3">' if status == "processing" else ""
            body = {"processing": "正在合成，请稍候…", "failed": "这次合成未完成，请稍后重试。",
                    "ready": f'<audio controls preload="metadata" src="?voice={job}&amp;audio=1"></audio>'}[status]
            response = HTMLResponse(f"""<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">{refresh}
<title>星澪的语音</title><style>body{{margin:0;display:grid;place-items:center;height:100svh;
background:#10172a;color:#f1f5ff;font:17px system-ui;text-align:center}}
audio{{max-width:88vw}}p{{color:#a6badc;font-size:14px}}</style>
<main><h2>星澪的语音</h2>{body}<p>合成语音 · 生成后保留 15 分钟</p></main></html>""", headers=headers)
    except (ValueError, KeyError, OSError):
        pass
    await response(scope, receive, send)
