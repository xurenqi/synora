"""Zero-GPU unit tests for Synora Link workstation connector hardening.

Covers:
1. Multi-cycle silent token refresh in background mode with zero browser popups.
2. Temporary 5xx/429 server error preserves refresh_token and recovers.
3. Network disconnect and recovery without process restart.
4. Refresh token revocation/expiry enters auth_required standby (exit 78), zero browser popups, startup stops retrying.
5. 15-digit seed validation in link_draw.StudioWorker without invoking ComfyUI/GPU.
6. Diagnostic logging strictly excludes sensitive credentials/tokens/prompts.
"""
import asyncio
import json
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import httpx2 as httpx
from mcp.shared.auth import OAuthClientInformationFull, OAuthClientMetadata, OAuthMetadata, OAuthToken

sys.path.insert(0, str(Path(__file__).resolve().parent))
import link_auth
import link_vault

try:
    import link_startup
except ModuleNotFoundError:
    link_startup = None

try:
    import link_draw
except ModuleNotFoundError:
    link_draw = None


class TestWorkstationConnector(unittest.TestCase):
    def _make_vault_with_token(self, root: Path, expires_in: int = 3600, refresh_token: str = "rt-secret-1"):
        vault = link_vault.Vault(root)
        client_info = OAuthClientInformationFull(
            client_id="cid-test",
            redirect_uris=["http://127.0.0.1:38147/callback/synora-draw"],
        )
        meta = OAuthMetadata(
            issuer="https://red-paper-86d2.cloudflareaccess.com",
            authorization_endpoint="https://red-paper-86d2.cloudflareaccess.com/authorize",
            token_endpoint="https://red-paper-86d2.cloudflareaccess.com/token",
        )
        asyncio.run(vault.set_client_info(client_info))
        vault.set_oauth_metadata(meta)
        asyncio.run(
            vault.set_tokens(
                OAuthToken(
                    access_token="at-initial-secret",
                    token_type="Bearer",
                    expires_in=expires_in,
                    refresh_token=refresh_token,
                )
            )
        )
        return vault

    def test_1_multi_cycle_silent_refresh_no_browser(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            vault = self._make_vault_with_token(root, expires_in=10, refresh_token="rt-keep-me")
            # Force token expiry into the past so proactive refresh triggers
            vault.data["expiry"] = time.time() - 5
            vault.save()

            browser_calls = []

            async def fake_login(uri):
                browser_calls.append(uri)

            async def fake_cb():
                raise AssertionError("callback must not be invoked in background mode")

            refresh_count = 0

            def handler(request: httpx.Request) -> httpx.Response:
                nonlocal refresh_count
                if str(request.url) == "https://red-paper-86d2.cloudflareaccess.com/token":
                    refresh_count += 1
                    # Simulate AS omitting refresh_token on cycle 2 (RFC 6749 §6)
                    body = {
                        "access_token": f"at-rotated-{refresh_count}",
                        "token_type": "Bearer",
                        "expires_in": 120,
                    }
                    if refresh_count != 2:
                        body["refresh_token"] = f"rt-rotated-{refresh_count}"
                    return httpx.Response(200, json=body)
                if request.url.path == "/mcp":
                    return httpx.Response(200, json={"ok": True})
                return httpx.Response(404)

            async def run_3_cycles():
                auth = link_auth.HardenedOAuthProvider(
                    link_auth.URL,
                    OAuthClientMetadata(
                        client_name="Synora Link Studio",
                        redirect_uris=[link_auth.REDIRECT],
                        grant_types=["authorization_code", "refresh_token"],
                        response_types=["code"],
                        token_endpoint_auth_method="none",
                    ),
                    vault,
                    fake_login,
                    fake_cb,
                    vault=vault,
                    root=root,
                    allow_interactive=False,
                )
                async with httpx.AsyncClient(auth=auth, transport=httpx.MockTransport(handler)) as client:
                    for cycle in range(3):
                        r = await client.post(link_auth.URL + "?studio=1", json={})
                        self.assertEqual(r.status_code, 200)
                        # Simulate passage of time across token validity window
                        auth.context.token_expiry_time = time.time() - 10

            asyncio.run(run_3_cycles())
            self.assertEqual(refresh_count, 3)
            self.assertEqual(len(browser_calls), 0)
            self.assertTrue(vault.has_refresh_token())
            log_text = (root / "connector.log").read_text("utf-8")
            self.assertIn("silent_refresh_ok", log_text)
            self.assertNotIn("rt-keep-me", log_text)
            self.assertNotIn("at-rotated-", log_text)

    def test_2_temp_5xx_preserves_tokens_and_recovers(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            vault = self._make_vault_with_token(root, expires_in=10, refresh_token="rt-preserve")
            vault.data["expiry"] = time.time() - 5
            vault.save()

            calls = {"token": 0}

            def handler(request: httpx.Request) -> httpx.Response:
                if str(request.url) == "https://red-paper-86d2.cloudflareaccess.com/token":
                    calls["token"] += 1
                    if calls["token"] == 1:
                        return httpx.Response(503, text="Service Unavailable")
                    return httpx.Response(
                        200,
                        json={"access_token": "at-after-503", "token_type": "Bearer", "expires_in": 300},
                    )
                return httpx.Response(200, json={})

            async def run_flow():
                auth = link_auth.HardenedOAuthProvider(
                    link_auth.URL,
                    OAuthClientMetadata(
                        client_name="Synora Link Studio",
                        redirect_uris=[link_auth.REDIRECT],
                        grant_types=["authorization_code", "refresh_token"],
                        response_types=["code"],
                        token_endpoint_auth_method="none",
                    ),
                    vault,
                    mock.AsyncMock(),
                    mock.AsyncMock(),
                    vault=vault,
                    root=root,
                    allow_interactive=False,
                )
                async with httpx.AsyncClient(auth=auth, transport=httpx.MockTransport(handler)) as client:
                    with self.assertRaises(link_auth.TempServerError) as ctx:
                        await client.post(link_auth.URL + "?studio=1", json={})
                    self.assertEqual(ctx.exception.status_code, 503)
                    # Token MUST still be intact after 503
                    self.assertTrue(auth.context.can_refresh_token())
                    # Retry succeeds without interactive login
                    r = await client.post(link_auth.URL + "?studio=1", json={})
                    self.assertEqual(r.status_code, 200)

            asyncio.run(run_flow())
            self.assertEqual(calls["token"], 2)

    def test_3_revoked_refresh_token_enters_auth_required_no_browser(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            vault = self._make_vault_with_token(root, expires_in=10, refresh_token="rt-revoked")
            vault.data["expiry"] = time.time() - 5
            vault.save()

            browser_opened = []

            def handler(request: httpx.Request) -> httpx.Response:
                if str(request.url) == "https://red-paper-86d2.cloudflareaccess.com/token":
                    return httpx.Response(400, json={"error": "invalid_grant"})
                return httpx.Response(401)

            async def run_flow():
                auth = link_auth.HardenedOAuthProvider(
                    link_auth.URL,
                    OAuthClientMetadata(
                        client_name="Synora Link Studio",
                        redirect_uris=[link_auth.REDIRECT],
                        grant_types=["authorization_code", "refresh_token"],
                        response_types=["code"],
                        token_endpoint_auth_method="none",
                    ),
                    vault,
                    lambda uri: browser_opened.append(uri),
                    mock.AsyncMock(),
                    vault=vault,
                    root=root,
                    allow_interactive=False,
                )
                async with httpx.AsyncClient(auth=auth, transport=httpx.MockTransport(handler)) as client:
                    with self.assertRaises(link_auth.AuthRequiredError):
                        await client.post(link_auth.URL + "?studio=1", json={})

            asyncio.run(run_flow())
            self.assertEqual(browser_opened, [])
            if link_startup is not None:
                # Verify link_startup.start() stops immediately on EXIT_AUTH_REQUIRED (78)
                fake_proc = mock.Mock()
                fake_proc.wait.return_value = link_startup.EXIT_AUTH_REQUIRED
                with mock.patch.object(link_startup, "running", return_value=False), \
                     mock.patch.object(link_startup, "run", return_value=fake_proc) as m_run, \
                     mock.patch.object(link_startup, "log") as m_log, \
                     mock.patch.object(link_startup.time, "sleep") as m_sleep:
                    link_startup.start()
                    self.assertEqual(m_run.call_count, 1)
                    self.assertEqual(m_sleep.call_count, 0)
                    m_log.assert_any_call("Auth required; run link_draw.cmd to authorize")

    def test_4_network_disconnect_and_recovery_in_run_connector(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._make_vault_with_token(root, expires_in=3600, refresh_token="rt-ok")

            step = {"n": 0}

            def handler(request: httpx.Request) -> httpx.Response:
                step["n"] += 1
                if step["n"] == 1:
                    # Handshake tools/list
                    return httpx.Response(200, json={"result": {"tools": [{"name": "list_models"}, {"name": "draw", "description": "previous_task_id"}, {"name": "draw_result", "description": "JPEG"}]}})
                if step["n"] == 2:
                    # Simulate network disconnect on poll
                    raise httpx.ConnectError("network down")
                if step["n"] == 3:
                    # Network recovered -> healthy empty poll
                    return httpx.Response(200, json={})
                if step["n"] == 4:
                    # Metadata refresh
                    return httpx.Response(200, json={"result": {"tools": [{"name": "draw", "description": "previous_task_id"}, {"name": "draw_result", "description": "JPEG"}]}})
                # End loop cleanly via 403 revoked after verifying recovery
                return httpx.Response(403, json={"error": "revoked"})

            orig_client = httpx.AsyncClient

            def patched_client(*args, **kwargs):
                kwargs["transport"] = httpx.MockTransport(handler)
                kwargs.pop("trust_env", None)
                return orig_client(*args, **kwargs)

            with mock.patch.dict("os.environ", {"SYNORA_DRAW_STATE_DIR": td}), \
                 mock.patch.object(link_auth.httpx, "AsyncClient", side_effect=patched_client), \
                 mock.patch.object(link_auth.asyncio, "sleep", new=mock.AsyncMock()):
                rc = asyncio.run(link_auth.run_connector(interactive=False))

            self.assertEqual(rc, link_auth.EXIT_AUTH_REQUIRED)
            log_text = (root / "connector.log").read_text("utf-8")
            self.assertIn("handshake_ok", log_text)
            self.assertIn("network_error", log_text)
            self.assertIn("connected", log_text)
            self.assertIn("poll_forbidden", log_text)

    def test_5_link_draw_15digit_seed_validation_no_gpu(self):
        if link_draw is None:
            self.skipTest("link_draw runs under workstation runtime python")
        worker = link_draw.StudioWorker()
        # Reject out-of-range or non-int seeds before touching ComfyUI
        for bad_seed in (-1, 10**15, "148930992604151", True):
            with self.assertRaises(ValueError):
                worker.render({"model": "WAI-XL", "prompt": "test", "seed": bad_seed})

        # Valid 15-digit seed passes validation and reaches ensure_station (mocked, zero GPU!)
        with mock.patch("link_startup.ensure_station", side_effect=RuntimeError("STOP_BEFORE_GPU")):
            for good_seed in (0, 148930992604151, 999999999999999):
                with self.assertRaisesRegex(RuntimeError, "STOP_BEFORE_GPU"):
                    worker.render({"model": "WAI-XL", "prompt": "test", "seed": good_seed})

    def test_6_diag_log_strips_secrets(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            link_auth.diag_log(
                root,
                "test_event",
                http_status=200,
                access_token="SECRET_AT",
                refresh_token="SECRET_RT",
                device_key="SECRET_KEY",
                jwt="SECRET_JWT",
                prompt="SECRET_PROMPT",
            )
            txt = (root / "connector.log").read_text("utf-8")
            self.assertIn("http_status=200", txt)
            for s in ("SECRET_AT", "SECRET_RT", "SECRET_KEY", "SECRET_JWT", "SECRET_PROMPT"):
                self.assertNotIn(s, txt)

    def test_7_link_draw_hq_widescreen_2560_no_gpu(self):
        if link_draw is None:
            self.skipTest("link_draw runs under workstation runtime python")
        worker = link_draw.StudioWorker()
        # Reject invalid mode, target_long_edge, width, or total pixels before touching ComfyUI
        bad_cases = [
            {"model": "WAI-XL", "prompt": "t", "seed": 1, "mode": "ultra"},
            {"model": "WAI-XL", "prompt": "t", "seed": 1, "mode": "hq", "target_long_edge": 4096},
            {"model": "WAI-XL", "prompt": "t", "seed": 1, "mode": "hq", "target_long_edge": 512},
            {"model": "WAI-XL", "prompt": "t", "seed": 1, "width": 1600, "height": 896},
            {"model": "WAI-XL", "prompt": "t", "seed": 1, "width": 1536, "height": 1024},
        ]
        for case in bad_cases:
            with self.assertRaises(ValueError):
                worker.render(case)
        # Accept 16:9 widescreen presets + mode="hq" + target_long_edge=2560
        with mock.patch("link_startup.ensure_station", side_effect=RuntimeError("STOP_BEFORE_GPU")):
            for w, h, tle in ((1280, 720, 2560), (1344, 768, 2560), (1536, 864, 2560)):
                with self.assertRaisesRegex(RuntimeError, "STOP_BEFORE_GPU"):
                    worker.render({"model": "WAI-XL", "prompt": "t", "seed": 42, "mode": "hq", "width": w, "height": h, "target_long_edge": tle})
        # Ensure _pick_final_image prefers hq_final (node 41) over hq_draft (node 9)
        imgs = [
            {"node_id": "9", "filename": "hq_draft_00001_.png", "url": "/api/v1/image?path=draft"},
            {"node_id": "41", "filename": "hq_final_00001_.png", "url": "/api/v1/image?path=final"},
        ]
        self.assertEqual(worker._pick_final_image(imgs)["filename"], "hq_final_00001_.png")


if __name__ == "__main__":
    unittest.main(verbosity=2)


