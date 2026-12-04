from contextlib import redirect_stdout, redirect_stderr
import io
import json
import unittest
from unittest.mock import patch
from pathlib import Path

from synora.install_cli import main


class InstallCLITests(unittest.TestCase):
    args = ["--root", "/isolated/data", "--decision", "/etc/test/decision.json",
            "--config", "/etc/test/worker.json"]

    def test_delegates_existing_decision_and_returns_receipt(self):
        receipt = {"state": "ordinary_initialized_not_released", "release_authorized": False}
        out = io.StringIO()
        with patch("synora.install_cli.os.geteuid", return_value=1001), patch(
                "synora.install_cli.initialize_fresh_chat", return_value=receipt) as init, redirect_stdout(out):
            self.assertEqual(main(self.args), 0)
        init.assert_called_once_with(Path("/isolated/data"),
            decision_path=Path("/etc/test/decision.json"), config_path=Path("/etc/test/worker.json"))
        self.assertEqual(json.loads(out.getvalue()), receipt)

    def test_failure_does_not_leak_policy_or_retry(self):
        out = io.StringIO()
        with patch("synora.install_cli.os.geteuid", return_value=1001), patch(
                "synora.install_cli.initialize_fresh_chat", side_effect=PermissionError("synthetic private data")) as init, redirect_stderr(out):
            self.assertEqual(main(self.args), 2)
        init.assert_called_once()
        self.assertNotIn("synthetic private data", out.getvalue())
        self.assertFalse(json.loads(out.getvalue())["release_authorized"])

    def test_root_and_relative_paths_are_rejected(self):
        for uid, args in ((0, self.args), (1001, ["--root", "relative"] + self.args[2:])):
            with patch("synora.install_cli.os.geteuid", return_value=uid), patch(
                    "synora.install_cli.initialize_fresh_chat") as init, redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit) as error:
                    main(args)
                self.assertEqual(error.exception.code, 2)
                init.assert_not_called()
