import io
import json
import runpy
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

from wechat_ai_exporter.cli import main
from wechat_ai_exporter.discovery import DiscoveryReport
from wechat_ai_exporter.models import InstallationCandidate


class Build42157Tests(unittest.TestCase):
    @staticmethod
    def installation(version="4.2.1.57", running=True):
        return InstallationCandidate(
            Path("private-dir") / version / "Weixin.exe", version, "AMD64",
            running_process_ids=(123,) if running else (),
        )

    def invoke(self, args, installations):
        stdout = io.StringIO()
        report = DiscoveryReport(installations, (), {"enabled": False})
        with (
            mock.patch("wechat_ai_exporter.cli.discover", return_value=report),
            mock.patch("wechat_ai_exporter.cli._doctor_payload", return_value={"aes_backend_available": True}),
            redirect_stdout(stdout),
        ):
            code = main(args)
        return code, stdout.getvalue()

    def test_discovery_identifies_installed_version_without_private_path(self):
        installed = (self.installation(running=False),)
        code, output = self.invoke(["discover", "--json"], installed)
        self.assertEqual(code, 0)
        self.assertNotIn("private-dir", output)
        payload = json.loads(output)
        self.assertEqual(payload["installations"][0]["version"], "4.2.1.57")
        self.assertNotIn("compatibility_notice", payload)
        _, text = self.invoke(["discover"], installed)
        self.assertEqual(text.strip(), "Found 1 installation(s) and 0 account data set(s).")

    def test_onboard_preserves_status_and_privacy(self):
        running = (self.installation(),)
        code, output = self.invoke(["onboard", "--json"], running)
        payload = json.loads(output)
        self.assertEqual(code, 2)
        self.assertEqual(payload["status"], "needs_fixed_drive_scan")
        self.assertFalse(payload["process_memory_read"])
        self.assertFalse(payload["network_used"])
        self.assertEqual(payload["message_bodies_read"], 0)
        self.assertNotIn("compatibility_notice", payload)
        _, text = self.invoke(["onboard"], running)
        self.assertEqual(text.strip(), f"{payload['status']}: {payload['next_action']}")

    def test_onboard_still_requests_login_when_wechat_is_closed(self):
        code, output = self.invoke(["onboard", "--json"], (self.installation(running=False),))
        self.assertEqual(code, 2)
        self.assertEqual(json.loads(output)["status"], "open_wechat")

    def test_inactive_install_does_not_warn_for_running_older_build(self):
        installs = (self.installation(running=False), self.installation("4.2.0.53"))
        _, output = self.invoke(["onboard", "--json"], installs)
        self.assertNotIn("compatibility_notice", json.loads(output))

    def test_other_builds_keep_original_discovery_output(self):
        for version in ("4.2.0.53", "4.2.1.570", "unknown"):
            with self.subTest(version=version):
                _, output = self.invoke(["discover", "--json"], (self.installation(version),))
                self.assertNotIn("compatibility_notice", json.loads(output))

    def test_harness_goes_straight_to_account_choice(self):
        script = Path(__file__).resolve().parents[1] / "skill" / "deepseek-harness" / "local_export.py"
        with mock.patch.object(sys, "path", sys.path.copy()):
            active_account = runpy.run_path(str(script))["active_account"]
        account = {"layout": "weixin-4", "freshness": "active"}
        report = {"installations": [{"version": "4.2.1.57", "running": True}], "accounts": [account]}
        stdout = io.StringIO()
        with mock.patch.dict(active_account.__globals__, cli=lambda *args: report,
                             choose=lambda items, *_: items[0]), redirect_stdout(stdout):
            self.assertIs(active_account(), account)
        self.assertEqual(stdout.getvalue(), "")
