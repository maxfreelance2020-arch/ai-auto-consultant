"""Web deployment contracts, including the committed offline build."""
import os
import unittest
from unittest.mock import patch

from aiohttp.test_utils import TestClient, TestServer

from bot.knowledge import ROOT
from bot.server import create_app, frame_ancestors
from scripts.standalone import render


class PortfolioTests(unittest.IsolatedAsyncioTestCase):
    async def test_frame_ancestors(self):
        for setting, expected in [
            ("", "'self'"),
            ("'self' https://example.org/", "'self' https://example.org"),
            ("'none'", "'none'"),
            ("https://cars.example:8443", "https://cars.example:8443"),
        ]:
            with self.subTest(setting=setting), patch.dict(os.environ, ALLOWED_FRAME_ANCESTORS=setting):
                async with TestClient(TestServer(create_app())) as client:
                    response = await client.get("/?mode=demo&embed=1")
                    self.assertEqual(response.status, 200)
                    self.assertIn("frame-ancestors " + expected, response.headers["Content-Security-Policy"])
                    self.assertIn("sandbox-open", await response.text())

    def test_invalid_frame_policies_rejected(self):
        for setting in ("*", "https://trusted; script-src *", "'none' 'self'", "https://bad/path",
                        "http://example.org:90000", "https://user@example.org", "javascript:alert(1)"):
            with self.subTest(setting=setting), self.assertRaises(ValueError):
                frame_ancestors(setting)

    async def test_public_assets(self):
        async with TestClient(TestServer(create_app())) as client:
            for path in ("sandbox.css", "sandbox.js", "inspector.js", "knowledge.js", "app.js", "demo.js"):
                response = await client.get("/" + path)
                self.assertEqual(response.status, 200)
                self.assertEqual(await response.read(), (ROOT / "web" / path).read_bytes())
            self.assertLessEqual((ROOT / "web/assets/vladivostok.webp").stat().st_size, 90000)

    def test_single_file_is_current_and_self_contained(self):
        html = (ROOT / "dist/apex-auto-ai.html").read_text(encoding="utf-8")
        self.assertTrue(html == render(), "Run python scripts/standalone.py")
        self.assertIn("data-offline", html)
        self.assertIn("data:image/webp;base64,", html)
        self.assertNotIn("<script defer src=", html)
        self.assertNotIn('rel="stylesheet"', html)
        self.assertNotIn("assets/", html)
