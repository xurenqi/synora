import asyncio
import hashlib
import json
import logging
import os
import pathlib
import secrets
import sys
import time
import urllib.parse as u
import webbrowser

import httpx2 as httpx
from mcp.client.auth import OAuthClientProvider
from mcp.shared.auth import AuthorizationCodeResult, OAuthClientMetadata

from link_vault import Vault

logging.disable(logging.CRITICAL)

URL = os.environ.get("SYNORA_LINK_MCP_URL", "https://link-mcp.clemio.top/mcp")
ACCESS_HOST = os.environ.get("SYNORA_LINK_ACCESS_HOST", "red-paper-86d2.cloudflareaccess.com")
CALLBACK_PORT = int(os.environ.get("SYNORA_LINK_CALLBACK_PORT", "38147"))
CALLBACK_PATH = "/callback/synora-draw"
REDIRECT = f"http://127.0.0.1:{CALLBACK_PORT}{CALLBACK_PATH}"

EXIT_AUTH_REQUIRED = 78
PROACTIVE_REFRESH_MARGIN_S = 60.0
MAX_LOG_BYTES = 200_000


class AuthRequiredError(Exception):
    """Raised when silent recovery is impossible and explicit user authorization is needed."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


class TempServerError(Exception):
    """Raised on transient 5xx/429 upstream errors where tokens must be preserved."""

    def __init__(self, status_code: int):
        super().__init__(f"HTTP {status_code}")
        self.status_code = status_code


def _state_root() -> pathlib.Path:
    base = os.environ.get("SYNORA_DRAW_STATE_DIR")
    if base:
        root = pathlib.Path(base)
    else:
        root = pathlib.Path(os.environ["LOCALAPPDATA"]) / "SynoraDraw"
    root.mkdir(parents=True, exist_ok=True)
    return root


def diag_log(root: pathlib.Path, event: str, **fields) -> None:
    """Write sanitized, credential-free diagnostic line to connector.log."""
    safe = {}
    for k, v in fields.items():
        lk = k.lower()
        if any(s in lk for s in ("token", "secret", "key", "jwt", "auth_header", "password", "prompt")):
            continue
        safe[k] = v
    line = f"{time.strftime('%Y-%m-%d %H:%M:%S')} [{event}]"
    if safe:
        line += " " + " ".join(f"{k}={v}" for k, v in safe.items())
    log_path = root / "connector.log"
    try:
        if log_path.exists() and log_path.stat().st_size > MAX_LOG_BYTES:
            old = log_path.with_suffix(".log.1")
            os.replace(log_path, old)
        with log_path.open("a", encoding="utf-8") as f:
            f.write(line + "\n")
    except OSError:
        pass


def write_status(root: pathlib.Path, text: str) -> None:
    try:
        (root / "status.txt").write_text(text, encoding="utf-8")
    except OSError:
        pass


class HardenedOAuthProvider(OAuthClientProvider):
    """OAuthClientProvider with accurate expiry restore, metadata persistence,
    5xx token preservation, and strict suppression of unattended browser popups.
    """

    def __init__(self, *args, vault: Vault, root: pathlib.Path, allow_interactive: bool, **kwargs):
        super().__init__(*args, **kwargs)
        self._vault = vault
        self._root = root
        self.allow_interactive = allow_interactive
        self.interactive_used = False
        self.last_refresh_status: int | None = None

    async def _initialize(self) -> None:
        await super()._initialize()
        exp = self._vault.get_expiry()
        if exp is not None:
            # Subtract proactive margin so is_token_valid() triggers silent refresh before hard 401
            self.context.token_expiry_time = exp - PROACTIVE_REFRESH_MARGIN_S
        cached_meta = self._vault.get_oauth_metadata()
        if cached_meta is not None and self.context.oauth_metadata is None:
            self.context.oauth_metadata = cached_meta
        ttl = int(exp - time.time()) if exp else None
        diag_log(
            self._root,
            "oauth_init",
            has_tokens=bool(self.context.current_tokens),
            has_refresh=self._vault.has_refresh_token(),
            has_meta=bool(self.context.oauth_metadata),
            ttl_s=ttl,
        )

    async def _handle_oauth_metadata_response(self, response: httpx.Response) -> None:
        await super()._handle_oauth_metadata_response(response)
        if self.context.oauth_metadata is not None:
            self._vault.set_oauth_metadata(self.context.oauth_metadata)

    async def _handle_refresh_response(self, response: httpx.Response) -> bool:
        self.last_refresh_status = response.status_code
        if response.status_code >= 500 or response.status_code == 429:
            # Temporary AS/Cloudflare error: preserve existing tokens and abort cleanly
            diag_log(self._root, "silent_refresh_temp_error", http_status=response.status_code)
            raise TempServerError(response.status_code)

        if response.status_code != 200:
            # 400/401/403 (e.g. invalid_grant / revoked refresh token)
            diag_log(self._root, "silent_refresh_failed", http_status=response.status_code)
            if not self.allow_interactive:
                raise AuthRequiredError(f"refresh_rejected_http_{response.status_code}")
            return await super()._handle_refresh_response(response)

        ok = await super()._handle_refresh_response(response)
        if ok:
            exp = self._vault.get_expiry()
            if exp is not None:
                self.context.token_expiry_time = exp - PROACTIVE_REFRESH_MARGIN_S
            if self.context.oauth_metadata is not None:
                self._vault.set_oauth_metadata(self.context.oauth_metadata)
            ttl = int(exp - time.time()) if exp else None
            diag_log(self._root, "silent_refresh_ok", ttl_s=ttl, has_refresh=self._vault.has_refresh_token())
        return ok

    async def _perform_authorization_code_grant(self) -> tuple[str, str]:
        if not self.allow_interactive or self.interactive_used:
            diag_log(self._root, "interactive_auth_suppressed", allow=self.allow_interactive, used=self.interactive_used)
            raise AuthRequiredError("interactive_auth_required")
        self.interactive_used = True
        if self.context.oauth_metadata is not None:
            self._vault.set_oauth_metadata(self.context.oauth_metadata)
        diag_log(self._root, "interactive_auth_started")
        return await super()._perform_authorization_code_grant()

    async def _handle_token_response(self, response: httpx.Response) -> None:
        await super()._handle_token_response(response)
        exp = self._vault.get_expiry()
        if exp is not None:
            self.context.token_expiry_time = exp - PROACTIVE_REFRESH_MARGIN_S
        if self.context.oauth_metadata is not None:
            self._vault.set_oauth_metadata(self.context.oauth_metadata)
        # Once authorized, never auto-open browser again in background loop
        self.allow_interactive = False
        ttl = int(exp - time.time()) if exp else None
        diag_log(self._root, "interactive_auth_ok", ttl_s=ttl, has_refresh=self._vault.has_refresh_token())


async def run_connector(interactive: bool = False, verify_mode: bool = False) -> int:
    root = _state_root()
    keyfile = root / "device.key"
    if not keyfile.exists():
        with keyfile.open("x", encoding="utf-8") as f:
            f.write(secrets.token_hex(48))
    device_key = keyfile.read_text(encoding="utf-8").strip()
    vault = Vault(root)

    listener = None
    done = None

    async def login(uri: str) -> None:
        nonlocal listener, done
        assert u.urlsplit(uri).netloc == ACCESS_HOST
        done = asyncio.get_running_loop().create_future()
        state = u.parse_qs(u.urlsplit(uri).query)["state"][0]

        async def cb(reader, writer):
            try:
                lines = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), 5)
                target = u.urlsplit(lines.split()[1].decode())
                q = u.parse_qs(target.query)
                if target.path == CALLBACK_PATH and q.get("state") == [state] and "code" in q and not done.done():
                    done.set_result(AuthorizationCodeResult(code=q["code"][0], state=state, iss=q.get("iss", [None])[0]))
                    writer.write(
                        b"HTTP/1.1 200 OK\r\nConnection: close\r\nCache-Control: no-store\r\n\r\n"
                        b"Synora Draw authorized - you may close this tab."
                    )
                    await writer.drain()
            finally:
                writer.close()

        listener = await asyncio.start_server(cb, "127.0.0.1", CALLBACK_PORT)
        print("Browser authorization pending", flush=True)
        webbrowser.open(uri)

    async def callback():
        try:
            return await asyncio.wait_for(done, 420)
        finally:
            if listener is not None:
                listener.close()

    auth = HardenedOAuthProvider(
        URL,
        OAuthClientMetadata(
            client_name="Synora Link Studio",
            redirect_uris=[REDIRECT],
            grant_types=["authorization_code", "refresh_token"],
            response_types=["code"],
            token_endpoint_auth_method="none",
        ),
        vault,
        login,
        callback,
        vault=vault,
        root=root,
        allow_interactive=interactive,
    )

    diag_log(root, "connector_start", mode="interactive" if interactive else "background")

    backoff_s = 5.0
    max_backoff_s = 60.0
    handshake_ok = False
    ready = False
    test_task = None
    report = {}
    draw_python = os.environ.get("SYNORA_DRAW_PYTHON", str(pathlib.Path(__file__).resolve().parent / "runtime" / "python.exe"))
    draw_script = str(pathlib.Path(__file__).resolve().parent / "link_draw.py")

    async with httpx.AsyncClient(auth=auth, trust_env=False, timeout=30) as client:
        while True:
            try:
                if not handshake_ok:
                    r = await client.post(
                        URL,
                        json=dict(jsonrpc="2.0", id=1, method="tools/list"),
                        headers={"Accept": "application/json, text/event-stream"},
                    )
                    if r.status_code in (429, 500, 502, 503, 504):
                        raise TempServerError(r.status_code)
                    if r.status_code in (401, 403):
                        diag_log(root, "handshake_auth_rejected", http_status=r.status_code)
                        write_status(root, f"auth_required http={r.status_code}")
                        return EXIT_AUTH_REQUIRED
                    r.raise_for_status()
                    names = [t["name"] for t in r.json()["result"]["tools"]]
                    diag_log(root, "handshake_ok", tools=len(names), owner="list_models" in names)
                    print("Connected", len(names), "owner tools", "list_models" in names, flush=True)
                    if "list_models" not in names:
                        write_status(root, "auth_revoked non_owner")
                        return EXIT_AUTH_REQUIRED
                    handshake_ok = True
                    # After initial handshake succeeds, strictly disable interactive browser popups
                    auth.allow_interactive = False
                    backoff_s = 5.0

                r = await client.post(
                    URL + "?studio=1",
                    json=report,
                    headers={"X-Studio-Key": device_key, "Accept": "application/json, text/event-stream"},
                )
                if r.status_code in (429, 500, 502, 503, 504):
                    raise TempServerError(r.status_code)
                if r.status_code == 401:
                    diag_log(root, "poll_unauthorized", http_status=401)
                    write_status(root, "auth_required poll_401")
                    return EXIT_AUTH_REQUIRED
                if r.status_code == 403:
                    diag_log(root, "poll_forbidden", http_status=403)
                    write_status(root, "auth_revoked poll_403")
                    return EXIT_AUTH_REQUIRED
                if r.status_code != 200:
                    diag_log(root, "poll_unexpected_status", http_status=r.status_code)
                    await asyncio.sleep(backoff_s)
                    backoff_s = min(max_backoff_s, backoff_s * 2)
                    continue

                # Reset backoff on healthy poll
                backoff_s = 5.0

                if not ready:
                    meta = await client.post(
                        URL,
                        json=dict(jsonrpc="2.0", id=2, method="tools/list"),
                        headers={"Accept": "application/json, text/event-stream"},
                    )
                    if meta.status_code == 200:
                        desc = {t["name"]: t.get("description", "") for t in meta.json()["result"]["tools"]}
                        ready = "previous_task_id" in desc.get("draw", "") and "JPEG" in desc.get("draw_result", "")
                        write_status(root, f"connected tools={len(desc)} guide={ready}")
                        diag_log(root, "connected", tools=len(desc), guide=ready)

                if verify_mode and test_task is None:
                    from link_verify import verify
                    test_task = asyncio.create_task(verify(client))
                elif test_task and test_task.done():
                    try:
                        test_task.result()
                        print("Verified", flush=True)
                    except Exception as exc:
                        print("Verify failed", type(exc).__name__, flush=True)
                    verify_mode = False
                    test_task = None

                job = r.json()
                report = {}
                if not job:
                    await asyncio.sleep(5)
                    continue

                diag_log(root, "job_received", job_id=str(job.get("id", ""))[:8])
                report = {"id": job["id"]}
                p = await asyncio.create_subprocess_exec(
                    draw_python,
                    "-X",
                    "utf8",
                    draw_script,
                    stdin=-1,
                    stdout=-1,
                    creationflags=0x08000000 if os.name == "nt" else 0,
                )
                out, _ = await p.communicate(json.dumps(job["params"]).encode("utf-8"))
                if p.returncode == 0:
                    try:
                        report.update(json.loads(out.strip().splitlines()[-1]))
                        diag_log(root, "job_done", job_id=str(job.get("id", ""))[:8])
                    except (ValueError, IndexError):
                        diag_log(root, "job_invalid_output", job_id=str(job.get("id", ""))[:8])
                        print("Invalid render response", flush=True)
                else:
                    diag_log(root, "job_failed", job_id=str(job.get("id", ""))[:8], rc=p.returncode)

            except AuthRequiredError as exc:
                diag_log(root, "auth_required_standby", reason=exc.reason)
                write_status(root, f"auth_required {exc.reason}")
                print(f"Authorization required ({exc.reason}). Run link_draw.cmd to authorize.", flush=True)
                return EXIT_AUTH_REQUIRED
            except TempServerError as exc:
                diag_log(root, "server_temp_error", http_status=exc.status_code, retry_in_s=int(backoff_s))
                write_status(root, f"retrying_server http={exc.status_code}")
                await asyncio.sleep(backoff_s)
                backoff_s = min(max_backoff_s, backoff_s * 2)
            except (httpx.TransportError, OSError) as exc:
                diag_log(root, "network_error", err=type(exc).__name__, retry_in_s=int(backoff_s))
                write_status(root, f"retrying_network err={type(exc).__name__}")
                await asyncio.sleep(backoff_s)
                backoff_s = min(max_backoff_s, backoff_s * 2)


if __name__ == "__main__":
    import msvcrt

    root = _state_root()
    guard = (root / "link.lock").open("a+b")
    try:
        msvcrt.locking(guard.fileno(), msvcrt.LK_NBLCK, 1)
    except OSError:
        sys.exit(0)

    is_bg = "--background" in sys.argv
    is_interactive = ("--login" in sys.argv or "--interactive" in sys.argv) or (not is_bg)
    is_verify = "--verify" in sys.argv
    try:
        rc = asyncio.run(run_connector(interactive=is_interactive, verify_mode=is_verify))
        sys.exit(rc)
    except Exception as e:
        diag_log(root, "connector_unhandled_error", err=type(e).__name__)
        print(str(e)[:120] if isinstance(e, TypeError) else type(e).__name__, getattr(getattr(e, "response", None), "status_code", ""))
        sys.exit(1)
