import os
import pathlib
import subprocess
import sys
import time

import psutil
import requests

EXIT_AUTH_REQUIRED = 78

base = pathlib.Path(__file__).resolve().parent
os.chdir(base)
root = pathlib.Path(os.environ.get("SYNORA_DRAW_STATE_DIR") or (pathlib.Path(os.environ["LOCALAPPDATA"]) / "SynoraDraw"))
root.mkdir(parents=True, exist_ok=True)


def _connector_python() -> pathlib.Path:
    env_py = os.environ.get("SYNORA_LINK_PYTHON")
    if env_py:
        return pathlib.Path(env_py)
    repo = os.environ.get("SYNORA_LINK_REPO")
    if repo:
        cand = pathlib.Path(repo) / ".venv" / "Scripts" / "python.exe"
        if cand.exists():
            return cand
    for cand in (
        base.parent / "Synora-Link-integration" / ".venv" / "Scripts" / "python.exe",
        base / "runtime" / "python.exe",
    ):
        if cand.exists():
            return cand
    return pathlib.Path(sys.executable)


def log(msg: str) -> None:
    (root / "startup.txt").write_text(time.strftime("%F %T ") + msg, encoding="utf-8")


def running(script: str) -> bool:
    for p in psutil.process_iter(["name"]):
        if (p.info["name"] or "").lower() not in ("python.exe", "pythonw.exe"):
            continue
        try:
            if any(pathlib.Path(a).name == script for a in p.cmdline()[1:]) and pathlib.Path(p.cwd()) == base:
                return True
        except (psutil.Error, OSError):
            pass
    return False


def online(port: int, path: str) -> bool:
    try:
        return requests.get(f"http://127.0.0.1:{port}/" + path, timeout=3).status_code == 200
    except requests.RequestException:
        return False


def run(args):
    return subprocess.Popen(
        args,
        cwd=base,
        creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def gate():
    import msvcrt

    f = (root / "workstation.lock").open("a+b")
    try:
        msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
    except OSError:
        raise SystemExit("Drawing or station operation in progress. Try again after completion.")
    return f


def gateway():
    for proc in psutil.process_iter(["name"]):
        if (proc.info["name"] or "").lower() != "python.exe":
            continue
        try:
            args = proc.cmdline()
            if (
                len(args) == 2
                and pathlib.Path(proc.exe()) == base / "runtime/python.exe"
                and (pathlib.Path(proc.cwd()) / args[1]).resolve() == base / "studio_web.py"
            ):
                yield proc
        except (OSError, psutil.Error):
            pass


def stop():
    with gate():
        if run([base / "runtime/python.exe", "station.py", "stop"]).wait(30):
            sys.exit("Cannot stop safely. Check queued or running jobs.")
        if online(8199, "system_stats"):
            sys.exit("Unmanaged ComfyUI instance left running.")
        for proc in gateway():
            proc.terminate()
            proc.wait(15)
        if online(8198, "api/v1/health"):
            sys.exit("Unmanaged gateway left running.")
        log("Station off; connector unchanged")


def ensure_station():
    py = base / "runtime/python.exe"
    if not online(8199, "system_stats"):
        if run([py, "station.py", "start", "quiet"]).wait(300):
            raise RuntimeError("ComfyUI")
    if not online(8198, "api/v1/health"):
        if not list(gateway()):
            run([py, base / "studio_web.py"])
        for _ in range(60):
            if online(8198, "api/v1/health"):
                break
            time.sleep(2)
        else:
            raise RuntimeError("gateway")
    log("Workstation online")


def start():
    if running("link_auth.py"):
        log("Existing connector reused")
        return
    py = str(_connector_python())
    for attempt in range(4):
        log("Connecting (background)")
        child = run([py, "-X", "utf8", "link_auth.py", "--background"])
        rc = child.wait()
        if rc == 0:
            return
        if rc == EXIT_AUTH_REQUIRED:
            # Never auto-retry or pop browser when explicit user authorization is required
            log("Auth required; run link_draw.cmd to authorize")
            return
        log(f"Connection ended (rc={rc}); retrying")
        if attempt < 3:
            time.sleep(45)
    log("Reconnect manually with link_draw.cmd")


if __name__ == "__main__":
    import msvcrt

    if "stop" in sys.argv:
        stop()
        sys.exit()
    guard = (root / "startup.lock").open("a+b")
    try:
        msvcrt.locking(guard.fileno(), msvcrt.LK_NBLCK, 1)
    except OSError:
        sys.exit()
    try:
        start()
    except Exception as e:
        log("Startup failed: " + type(e).__name__)
