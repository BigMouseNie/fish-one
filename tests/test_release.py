"""Offline tests. Set FISH_ARCHIVES to also exercise genuine release bundles."""

import hashlib
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from deploy import init_env
from server import setup_plugins as plugins


class ReleaseTests(unittest.TestCase):
    def test_access_code(self):
        with tempfile.TemporaryDirectory() as folder:
            env = Path(folder) / "test.env"
            old = os.umask(0o077)
            try:
                with (
                    patch("sys.argv", ["init_env", str(env)]),
                    patch("sys.stdin.isatty", return_value=True),
                    patch("sys.stdout.isatty", return_value=True),
                    patch.object(init_env.getpass, "getpass", return_value="dummy"),
                    patch("builtins.print") as output,
                ):
                    init_env.main()
                    code = output.call_args.args[0]
                    normalized = code.replace("-", "").upper()
                    self.assertEqual(len(normalized), 32)
                    text = env.read_text("utf8")
                    self.assertNotIn(code, text)
                    self.assertIn(
                        "FISH_OWNER_HASH="
                        + hashlib.sha256(normalized.encode()).hexdigest(),
                        text,
                    )
                    with self.assertRaises(FileExistsError):
                        init_env.main()
            finally:
                os.umask(old)

    def test_reject_modified_zip(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            version = plugins.RELEASES["tide"][0]
            (root / f"astrbot_plugin_fish_tide-{version}.zip").write_bytes(b"damaged")
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                plugins.install(root / "data", "server", "demo", root)
            self.assertFalse((root / "data/plugins").exists())

    @unittest.skipUnless(os.getenv("FISH_ARCHIVES"), "no release bundles")
    def test_plugins(self):
        with tempfile.TemporaryDirectory() as folder:
            data = Path(folder) / "data"
            source = Path(os.environ["FISH_ARCHIVES"])
            plugins.install(data, "server", "demo", source)
            for name in plugins.RELEASES:
                plugin = plugins.PREFIX + name
                cfg = json.loads(
                    (data / "config" / (plugin + "_config.json")).read_text("utf8")
                )
                self.assertEqual(cfg["binding"]["persona_id"], "demo")
                self.assertTrue((data / "plugins" / plugin / "main.py").is_file())
            with self.assertRaises(FileExistsError):
                plugins.install(data, "server", "other", source)
