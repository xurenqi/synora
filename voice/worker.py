"""Socket-activated, one renderer at a time. No content in logs."""
import json
import re
import socket
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path("/var/lib/mio-voice")
TTL = 900


def available():
    for line in Path("/proc/meminfo").read_text().splitlines():
        if line.startswith("MemAvailable:"):
            return int(line.split()[1]) >= 1200 * 1024
    return False


def clean():
    for file in ROOT.iterdir():
        if re.fullmatch(r"[a-f0-9]{40}\.(wav|part|wait|fail)", file.name):
            if time.time() - file.stat().st_mtime > TTL:
                file.unlink(missing_ok=True)


def main():
    listener = socket.socket(fileno=3)
    listener.settimeout(5)
    proc = None
    while True:
        clean()
        if proc and proc.poll() is not None:
            if proc.returncode == 0 and temp.is_file():
                temp.replace(base.with_suffix(".wav"))
                base.with_suffix(".wait").unlink(missing_ok=True)
            else:
                temp.unlink(missing_ok=True)
                base.with_suffix(".wait").replace(base.with_suffix(".fail"))
            proc = None
        if proc and time.monotonic() > deadline:
            proc.kill()
            proc.wait()
            continue
        try:
            conn, _ = listener.accept()
        except socket.timeout:
            if not proc and not any(ROOT.iterdir()):
                return
            continue
        with conn:
            try:
                conn.settimeout(2)
                with conn.makefile("rb") as f:
                    req = json.loads(f.readline(2048))
                text = req["text"]
                if not isinstance(text, str) or not 1 <= len(text.strip()) <= 60:
                    raise ValueError
                if proc or not available() or len(list(ROOT.iterdir())) >= 30:
                    conn.sendall(b"busy")
                    continue
                job = req["key"]
                if not re.fullmatch("[0-9a-f]{40}", job):
                    raise ValueError
                base = ROOT / job
                temp = base.with_suffix(".part")
                base.with_suffix(".wait").touch(mode=0o640)
                deadline = time.monotonic() + 100
                proc = subprocess.Popen([sys.executable, "-IB", "/opt/mio-voice/render.py", str(temp)],
                                        stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                                        stderr=subprocess.DEVNULL)
                proc.stdin.write(text.encode())
                proc.stdin.close()
                conn.sendall(job.encode())
            except (ValueError, KeyError, TypeError, OSError):
                pass


if __name__ == "__main__":
    main()
