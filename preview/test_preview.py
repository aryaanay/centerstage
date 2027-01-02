"""Static checks on the simulated preview. No browser needed.

Run from the repository root: python -B -m unittest preview/test_preview.py
"""
import json
from pathlib import Path
import re
import unittest

HERE = Path(__file__).resolve().parent
FIXTURE = HERE.parent / "fixtures/workspace.json"

class Preview(unittest.TestCase):
    def setUp(self):
        self.page = (HERE / "index.html").read_text(encoding="utf8")

    def test_embedded_data_matches_the_shared_fixture(self):
        # The page must open from Explorer, where a local file cannot fetch another.
        data = re.search(r'<script type="application/json" id="workspace">(.*?)</script>', self.page, re.S)
        embedded = json.loads(data[1])
        self.assertEqual(embedded, json.loads(FIXTURE.read_text(encoding="utf8")))
        self.assertEqual(embedded["mode"], "simulation")

    def test_page_cannot_reach_the_network_or_store_input(self):
        policy = re.search(r'http-equiv="Content-Security-Policy" content="([^"]*)"', self.page)[1]
        self.assertEqual(policy, "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; "
                                 "base-uri 'none'; form-action 'none'")
        for text in ("http://", "https://", "fetch(", "XMLHttpRequest", "WebSocket", "sendBeacon",
                     "localStorage", "sessionStorage", "indexedDB", "document.cookie",
                     "innerHTML", "ses_"):
            self.assertNotIn(text, self.page)

    def test_simulation_label_is_static_markup(self):
        # It must show even if the script fails.
        header = re.search(r"<header.*?</header>", self.page, re.S)[0]
        self.assertIn("Simulation", header)

if __name__ == "__main__":
    unittest.main()
