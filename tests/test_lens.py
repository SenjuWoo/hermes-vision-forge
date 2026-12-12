"""Google Lens page parsing (no network, no browser)."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hvforge import lens  # noqa: E402

# Trimmed shape of a rendered Lens results page: tab bar, AI overview with a
# hidden citation chip, source cards and an inline entity link split by a div,
# visual-match cards (one product card with its price outside the link), and
# web results whose site/URL pair renders twice.
PAGE = """<html><head><title>Google Search</title><script>var x = "Visual matches";</script></head><body>
<div><a href="/s?udm=1"><span>All</span></a><a href="/s?udm=44"><span>Visual matches</span></a>
<a href="/s?udm=2"><span>Feedback</span></a></div>
<div>AI Overview</div>
<div><span>AI Mode replied:</span></div>
<div>This appears to be <strong>The Birth of Venus</strong> by Sandro Botticelli, painted around 1484–1486.
<span aria-hidden="true"><span>Wikipedia</span><span>&nbsp;+1</span></span></div>
<div><a href="/goto?url=1"><div>Wikipedia</div><div>The Birth of Venus - Wikipedia</div></a></div>
<div><strong>Location:</strong> Housed in the <div><a href="/goto?url=2">Uffizi Galleries in Florence, Italy</a></div>.</div>
<div>Chip text +3</div>
<div>What would you like to explore next?</div>
<div>AI can make mistakes, so double-check responses</div>
<div><span>Visual matches</span></div>
<div><a href="/goto?url=3"><div>Wikipedia</div><div>The Birth of Venus - Wikipedia</div></a></div>
<div><span>CA$99*</span><a href="/goto?url=4"><div>Shop</div><div>Venus poster</div><div>In stock</div></a></div>
<div><a href="/goto?url=5"><div>Wikipedia</div><div>The Birth of Venus - Wikipedia</div></a></div>
<div>See more</div>
<div>Web results</div>
<div><h3>The Birth of Venus</h3><div>Wikipedia</div><cite>https://en.wikipedia.org › wiki › Venus</cite>
<div>Wikipedia</div><cite>https://en.wikipedia.org › wiki › Venus</cite>
<div>is a painting by Sandro Botticelli ...Read more</div></div>
<div>Footer Links</div><div>Privacy</div>
</body></html>"""


class LensParse(unittest.TestCase):
    def setUp(self):
        self.r = lens.parse_results(*lens.page_items(PAGE))

    def test_overview_prose_only(self):
        self.assertEqual(self.r["overview"], [
            "This appears to be The Birth of Venus by Sandro Botticelli, painted around 1484–1486.",
            "Location: Housed in the Uffizi Galleries in Florence, Italy.",
        ])

    def test_visual_matches_are_cards_after_the_heading(self):
        self.assertEqual(self.r["visual_matches"], [
            "Wikipedia — The Birth of Venus - Wikipedia",
            "CA$99* — Shop — Venus poster — In stock",
        ])  # the duplicate card is dropped; the tab label is not a result

    def test_web_results_drop_the_repeated_pair(self):
        self.assertEqual(self.r["web_results"], [
            "The Birth of Venus", "Wikipedia", "https://en.wikipedia.org › wiki › Venus",
            "is a painting by Sandro Botticelli ...",
        ])
        self.assertIsNone(self.r["blocked"])

    def test_format(self):
        t = lens.format_results(self.r, max_matches=1)
        self.assertIn("sent to Google", t)
        self.assertIn("IDENTIFICATION", t)
        self.assertIn("VISUAL MATCHES (1 of 2):", t)
        self.assertNotIn("CA$99", t)

    def test_block_page_and_unknown_layout(self):
        r = lens.parse_results(*lens.page_items(
            "<div>Our systems have detected unusual traffic from your computer network.</div><div>Other</div>"))
        self.assertIn("unusual traffic", r["blocked"])
        self.assertTrue(r["fallback_text"])
        self.assertIn("WARNING", lens.format_results(r))


class LensBrowser(unittest.TestCase):
    def test_env_override(self):
        with tempfile.TemporaryDirectory() as d:
            exe = Path(d) / "browser.exe"
            exe.write_bytes(b"")
            with mock.patch.dict(os.environ, {"HERMES_VISION_BROWSER": str(exe)}):
                self.assertEqual(lens.find_browser(), str(exe))
            with mock.patch.dict(os.environ, {"HERMES_VISION_BROWSER": str(Path(d) / "missing.exe")}):
                self.assertIsNone(lens.find_browser())

    def test_no_browser_is_a_clear_error(self):
        with mock.patch.object(lens, "find_browser", return_value=None):
            with self.assertRaisesRegex(RuntimeError, "HERMES_VISION_BROWSER"):
                lens.lens_search("x.png")


if __name__ == "__main__":
    unittest.main()
