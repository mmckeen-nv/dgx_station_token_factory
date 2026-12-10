"""Run with python3 on a Linux or macOS development host."""
import json
from pathlib import Path
import secrets
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from enroll_fleet import provider, setup_auth
from fleet_options import NOTICE, validate


class FleetSetupTests(unittest.TestCase):
    def test_stock_roster_and_defaults(self):
        self.assertEqual(validate({}), {"preset": "default"})
        with self.assertRaises(ValueError) as error:
            validate({"sandbox_agents": "one-worker"})
        self.assertEqual(str(error.exception), NOTICE)

    def test_provider_enrollment_exposes_only_public_settings(self):
        key = secrets.token_hex(32)
        options = dict(preset="custom", base_url="https://example.invalid/v1",
                       models=["example/model"], api_key=key, policy="provider-first",
                       balance="capacity", concurrency=8, output_tokens=8192,
                       context_tokens=131072, private_note=key)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            module = root / "external_routing.py"
            module.write_text("# site-provider.json")
            provider({"inference": options}, "windows", root)
            settings = json.loads((root / "site-provider.json").read_text())
            self.assertEqual(settings["models"], options["models"])
            self.assertNotIn("private_note", settings)
            self.assertNotIn(key, (root / "site-provider.json").read_text())
            self.assertNotIn(key, (root / "site-provider.credential").read_text())
            provider({}, "windows", root)
            self.assertFalse((root / "site-provider.credential").exists())

    def test_controller_keeps_rotated_credentials(self):
        with tempfile.TemporaryDirectory() as directory:
            app = Path(directory)
            setup_auth(app, "password")
            env = app / ".env.local"
            self.assertEqual(env.stat().st_mode & 0o777, 0o600)
            rotated = env.read_text().replace('"password"', json.dumps(secrets.token_hex(32)))
            env.write_text(rotated)
            setup_auth(app, "password")
            self.assertEqual(env.read_text(), rotated)


if __name__ == "__main__":
    unittest.main()
