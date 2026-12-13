"""Optional cross-service test with the production lab source and mock adapters."""
import unittest
import importlib.util

import httpx
from starlette.testclient import TestClient
from synora_link import test_lab as bridge
from rebuild.link_lab import scoped


@unittest.skipUnless(importlib.util.find_spec("rebuild.model_lab"), "requires lab source")
class OriginalLabTest(unittest.TestCase):
    def test_original_lab(self):
        from rebuild.test_model_lab import LabTests
        from rebuild.mcp_host import Chat, build_http_app
        lab = LabTests()
        lab.setUp()
        self.addCleanup(lab.doCleanups)
        fixture = bridge.BridgeTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        origin = "https://mcp.clemio.top"
        app = scoped(build_http_app(Chat(lab.settings.root, lab.models), lab.settings,
                                    fixture.auth, origin))
        with TestClient(app, base_url=origin) as backend:
            def proxy(req):
                response = backend.post("/lab/mcp", content=req.content, headers=dict(req.headers))
                return httpx.Response(response.status_code, content=response.content)
            fixture.lab.transport = httpx.MockTransport(proxy)
            self.assertEqual(fixture.names(), bridge.NAMES | bridge.MAIL)
            def call(name, **args):
                return fixture.h.output(fixture.call(name, args))
            self.assertEqual(len(call("list_models")["models"]), 2)
            result = call("run_inference", trial=bridge.TRIAL)
            self.assertIn("experiment_id", result)
            self.assertEqual(lab.models[1].request_completion.call_count, 1)
            eid = call("run_experiment", trials=[bridge.TRIAL])["experiment_id"]
            self.assertEqual(call("get_experiment", experiment_id=eid)["experiment_id"], eid)
            self.assertEqual(call("cancel_experiment", experiment_id=eid)["experiment_id"], eid)
