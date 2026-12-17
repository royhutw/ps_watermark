import sys
import unittest
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT / "src"))

from injector import inject, parse_aliases, split_line_ending
from timefmt import offset_text, timezone_text
from wm_config import load_config
from wm_ps import build_watermark_ps, ps_escape
from datetime import datetime
from zoneinfo import ZoneInfo


class Phase2Tests(unittest.TestCase):
    def setUp(self):
        self.cfg = load_config(PROJECT / "config" / "watermark.json")

    def fragment(self, width, height):
        return "%%BeginWatermark\ngsave\n%%EndWatermark\ngrestore\n"

    def test_ps_escape_backslash_and_parentheses(self):
        self.assertEqual(ps_escape(r"PC-01\john"), r"PC-01\\john")
        self.assertEqual(ps_escape(r"DOMAIN\user(1)"), r"DOMAIN\\user\(1\)")

    def test_dot_grid_is_compact_postscript_loop(self):
        fragment = build_watermark_ps(
            self.cfg,
            "2026-12-16 20:00 CST  UNKNOWN-PC\\unknown",
            595,
            842,
        )
        self.assertIn("dotStep", fragment)
        self.assertIn("} for", fragment)
        self.assertEqual(fragment.count("arc fill"), 1)
        self.assertLess(len(fragment), 100_000)

    def test_byte_fidelity_after_removing_marker(self):
        original = b"%!PS-Adobe-3.0\r\n%%Page: 1 1\r\ncontent\r\nLH\r\n%%PageTrailer\r\n%%EOF\r\n"
        result = inject(original, lambda w, h: "%%BeginWatermark\ngsave\n%%EndWatermark\ngrestore\n")
        for line in (b"%%BeginWatermark\n", b"%%EndWatermark\ngrestore\n"):
            pass
        stripped = result.data.replace(
            b"%%BeginWatermark\r\ngsave\r\n%%EndWatermark\r\ngrestore\r\n",
            b"",
        )
        stripped = stripped.replace(
            b"%%BeginWatermark\ngsave\n%%EndWatermark\ngrestore\n",
            b"",
        )
        self.assertEqual(stripped, original)

    def test_no_dsc_is_error_without_modification(self):
        original = b"%!PS simple\nshowpage\n"
        result = inject(original, self.fragment)
        self.assertEqual(result.data, original)
        self.assertEqual(result.page_count, 0)

    def test_nested_document_is_not_injected(self):
        original = (
            b"%%Page: 1 1\r\n"
            b"%%BeginDocument: nested\r\n"
            b"showpage\r\n"
            b"%%EndDocument\r\n"
            b"%%PageTrailer\r\n"
        )
        result = inject(original, self.fragment)
        nested_end = result.data.index(b"%%EndDocument")
        watermark_start = result.data.index(b"%%BeginWatermark")
        self.assertGreater(watermark_start, nested_end)
        self.assertEqual(result.fallback_page_trailer_count, 1)

    def test_alias_and_page_trailer(self):
        original = b"/LH/showpage\r\n%%Page: 1 1\r\ncontent\r\nLH\r\n%%PageTrailer\r\n"
        result = inject(original, self.fragment)
        self.assertEqual(result.injection_count, 1)
        self.assertIn(b"%%BeginWatermark", result.data)

    def test_alias_text_inside_strings_and_hex_is_ignored(self):
        original = (
            b"/LH/showpage\n"
            b"%%Page: 1 1\n"
            b"(LH) pop <4c48> pop <~LH> data~>\n"
            b"realcontent\n"
            b"LH\n"
            b"%%PageTrailer\n"
        )
        result = inject(original, self.fragment)
        self.assertEqual(result.injection_count, 1)
        self.assertEqual(result.output_aliases, ["LH@line5"])
        self.assertEqual(parse_aliases(original), {b"LH"})

    def test_timezone_displays(self):
        dt = datetime(2026, 7, 1, 12, 0, tzinfo=ZoneInfo("America/New_York"))
        base = dict(self.cfg)
        base["timezone"] = dict(base["timezone"])
        base["timezone"]["iana_name"] = "America/New_York"
        for display in ("abbrev", "iana", "offset", "abbrev_offset"):
            base["timezone"]["display"] = display
            value = timezone_text(dt, base)
            self.assertTrue(value)
        summer = timezone_text(dt, base)
        winter = timezone_text(datetime(2026, 1, 1, 12, 0, tzinfo=ZoneInfo("America/New_York")), base)
        self.assertTrue(summer)
        self.assertTrue(winter)

    def test_fixed_timezone(self):
        dt = datetime(2026, 12, 16, 12, 0, tzinfo=ZoneInfo("Asia/Taipei"))
        cfg = dict(self.cfg)
        cfg["timezone"] = dict(cfg["timezone"])
        cfg["timezone"]["iana_name"] = "Asia/Taipei"
        cfg["timezone"]["display"] = "offset"
        self.assertEqual(timezone_text(dt, cfg), "UTC+08:00")

    def test_numeric_abbrev_fallback(self):
        dt = datetime(2026, 12, 16, 12, 0, tzinfo=ZoneInfo("Etc/GMT-4"))
        cfg = dict(self.cfg)
        cfg["timezone"] = dict(cfg["timezone"])
        cfg["timezone"]["iana_name"] = "Etc/GMT-4"
        cfg["timezone"]["display"] = "abbrev"
        self.assertEqual(timezone_text(dt, cfg), "UTC+04:00")

    def test_split_line_endings_preserved(self):
        body, ending = split_line_ending(b"hello\r\n")
        self.assertEqual(body, b"hello")
        self.assertEqual(ending, b"\r\n")


if __name__ == "__main__":
    unittest.main()
