"""Synthetic generator and privacy regression tests; never use real source data."""
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest


GENERATOR = Path(__file__).resolve().parents[1] / "skills/speed-reader/scripts/build_reader.py"
DATA = re.compile(r'<script type="application/json" data-sr="data">(.*?)</script>', re.S)


class SpeedReaderTests(unittest.TestCase):
    def build(self, source, *options, title="Synthetic title", source_label="Synthetic source"):
        with tempfile.TemporaryDirectory() as directory:
            input_path = Path(directory) / "synthetic.txt"
            output_path = Path(directory) / "reader.html"
            input_path.write_text(source, encoding="utf-8")
            result = subprocess.run(
                [sys.executable, str(GENERATOR), "--input", str(input_path),
                 "--output", str(output_path), "--title", title, "--source", source_label,
                 *options], capture_output=True, text=True, encoding="utf-8",
            )
            return result, output_path.read_text(encoding="utf-8") if output_path.exists() else None

    def test_widget_is_default_and_contains_only_requested_data(self):
        result, html = self.build("Synthetic test.\n\nAnother paragraph.")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(html.startswith('<div id="speed-reader"'))
        self.assertEqual(json.loads(DATA.search(html).group(1)), {
            "title": "Synthetic title", "source": "Synthetic source",
            "text": "Synthetic test.\n\nAnother paragraph.",
            "wpm": 300, "theme": "auto", "font": "serif", "size": 44,
        })
        self.assertNotIn("synthetic.txt", html)
        self.assertNotIn("__READER_PAYLOAD__", html)

    def test_standalone_format_and_settings(self):
        result, html = self.build("One two three.", "--format", "html", "--theme", "sepia",
                                  "--font", "palatino", "--size", "52", "--wpm", "425")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(html.startswith("<!doctype html>"))
        data = json.loads(DATA.search(html).group(1))
        self.assertEqual((data["theme"], data["font"], data["size"], data["wpm"]),
                         ("sepia", "palatino", 52, 425))

    def test_untrusted_markup_round_trips_as_inert_json(self):
        attack = '</script><img src=x onerror="alert(1)"> & \u2028 end'
        result, html = self.build("Synthetic source " + attack, title=attack, source_label=attack)
        self.assertEqual(result.returncode, 0, result.stderr)
        payload = DATA.search(html).group(1)
        self.assertNotIn("<", payload)
        self.assertNotIn(">", payload)
        self.assertNotIn("&", payload)
        self.assertNotIn('<img src=x', html)
        data = json.loads(payload)
        self.assertEqual(data["title"], attack)
        self.assertEqual(data["source"], attack)
        self.assertEqual(data["text"], "Synthetic source " + attack)

    def test_no_network_or_persistent_storage_apis_in_template(self):
        result, html = self.build("Synthetic text.")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIsNone(re.search(r'https?://|\bfetch\s*\(|XMLHttpRequest|sendBeacon|'
                                    r'WebSocket|EventSource|localStorage|sessionStorage|'
                                    r'document\.cookie|indexedDB|@import|<script[^>]+src=',
                                    html, re.IGNORECASE))

    def test_empty_input_and_invalid_settings_fail_without_output(self):
        for text, args in [("   ", []), ("test", ["--wpm", "99"]), ("test", ["--size", "73"])]:
            with self.subTest(text=text, args=args):
                result, html = self.build(text, *args)
                self.assertNotEqual(result.returncode, 0)
                self.assertIsNone(html)


if __name__ == "__main__":
    unittest.main()
