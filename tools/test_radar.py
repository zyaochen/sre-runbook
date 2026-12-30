"""Unit tests validating the lightweight SRE Frontier Radar under radar/."""

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RADAR = ROOT / "radar"

ALLOWED_STATUSES = ("观察中", "已验证", "已并入")
HOME_PATH_RE = re.compile(r"/Users/[^/\s]+/|/home/[a-z][^/\s]*/")
BANNED_TERMS = ("公司内部", "我们公司", "我司", "内网")
URL_RE = re.compile(r"https?://[^\s)\]]+")


class TestRadar(unittest.TestCase):
    def test_radar_readme_and_entries_exist(self):
        readme = RADAR / "README.md"
        self.assertTrue(readme.is_file(), "missing radar/README.md")
        r_text = readme.read_text(encoding="utf-8")
        for kw in ("观察中", "已验证", "已并入", "毕业门槛"):
            self.assertIn(
                kw, r_text, f"radar/README.md missing lifecycle keyword: {kw}"
            )

        entries = sorted(p for p in RADAR.glob("20[0-9][0-9]-*.md"))
        self.assertGreaterEqual(len(entries), 3, "expected at least 3 radar entries")
        for entry in entries:
            self.assertIn(
                entry.name,
                r_text,
                f"radar entry {entry.name} must be indexed in radar/README.md",
            )

    def test_radar_entries_metadata_sources_and_hygiene(self):
        for path in sorted(RADAR.glob("*.md")):
            text = path.read_text(encoding="utf-8")
            rel = path.relative_to(ROOT)
            self.assertIsNone(
                HOME_PATH_RE.search(text),
                f"hardcoded home path found in {rel}",
            )
            for term in BANNED_TERMS:
                self.assertNotIn(term, text, f"banned term {term!r} found in {rel}")
            if path.name == "README.md":
                continue
            self.assertIn("观测日期", text, f"{rel} missing observation date")
            self.assertIn("当前状态", text, f"{rel} missing status field")
            self.assertTrue(
                any(st in text for st in ALLOWED_STATUSES),
                f"{rel} must contain a valid status from {ALLOWED_STATUSES}",
            )
            self.assertGreaterEqual(
                len(URL_RE.findall(text)),
                2,
                f"{rel} must cite at least 2 primary public source URLs",
            )


if __name__ == "__main__":
    unittest.main()
