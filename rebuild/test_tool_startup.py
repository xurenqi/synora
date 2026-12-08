import tempfile
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from rebuild import tool_startup as startup, web_lookup as web, exa_public

class StartupTests(unittest.TestCase):
    def test_disabled_and_one_per_process(self):
        env={"SYNORA_WEB_ENABLED":"1","SYNORA_EXA_MCP_ENABLED":"1","SYNORA_WEB_SOURCES":"auto","SYNORA_DATA_DIR":"/tmp/fixture"}
        tools={web.TOOL:("fixture",None)}
        with patch.object(startup,"_started_pid",None),patch.object(startup.threading,"Thread") as thread:
            startup.start({},tools)
            startup.start(env,{})
            thread.assert_not_called()
            startup.start(env,tools)
            startup.start(env,tools)
            thread.assert_called_once()
            thread.return_value.start.assert_called_once()
    def test_no_startup_for_plain_api_only(self):
        env={"SYNORA_WEB_ENABLED":"1","SYNORA_EXA_MCP_ENABLED":"1","SYNORA_WEB_SOURCES":"github,weather","SYNORA_DATA_DIR":"/tmp/fixture"}
        with patch.object(startup,"_started_pid",None),patch.object(startup.threading,"Thread") as thread:
            startup.start(env,{web.TOOL:("fixture",None)})
            thread.assert_not_called()
    def test_handshake_only_and_stateless(self):
        from types import SimpleNamespace
        for sid,status in (("fixture","session_ready"),(None,"stateless")):
            with tempfile.TemporaryDirectory() as root,patch.object(exa_public._pool,"run",side_effect=lambda deadline,fn:fn(SimpleNamespace(sid=sid))) as run:
                self.assertEqual(startup._warm_exa(root),status)
                run.assert_called_once()
    def test_cooldown_not_bypassed(self):
        with tempfile.TemporaryDirectory() as root:
            gate=startup.search_convergence.Gate(root)
            self.assertTrue(gate.reserve("mcp.exa.ai",2))
            gate.pause("mcp.exa.ai",600)
            with patch.object(startup.time,"sleep"),patch.object(exa_public._pool,"run") as run:
                self.assertEqual(startup._warm_exa(root),"cooldown")
                run.assert_not_called()
    def test_failure_degrades(self):
        with tempfile.TemporaryDirectory() as root,patch.object(exa_public._pool,"run",side_effect=TimeoutError("private")):
            self.assertEqual(startup._warm_exa(root),"timeout")
        with tempfile.TemporaryDirectory() as root,patch.object(exa_public._pool,"run",side_effect=HTTPError("https://example.org",429,"limited",{"Retry-After":"60"},None)):
            self.assertEqual(startup._warm_exa(root),"http_429")
            self.assertFalse(startup.search_convergence.Gate(root).reserve("mcp.exa.ai",2))
