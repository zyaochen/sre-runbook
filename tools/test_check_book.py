"""Tests for check_book.py: python3 -m unittest discover -s tools"""

import tempfile
import unittest
from pathlib import Path

import check_book


def article(**over):
    parts = {
        "head": "# SRE-02｜地基｜可靠性先是一笔账：SLI、SLO 与错误预算",
        "callout": "> 🎯 **这篇文档解决什么问题**：示例。\n>\n> 使用方式：示例。",
        "lead": "## 导读 · 先给结论\n\n" + "".join(f"- 结论[[{i}]](https://example.org/{i})\n" for i in range(1, 21)),
        "figs": "".join(f"![图 {i}](assets/02-slo/fig-{i:02d}.svg)\n\n" for i in range(1, 9)),
        "pad": "正文。" * 9000,
        "runbook": "## 11. Runbook：上线一个 SLO\n\n" + "".join(f"- [ ] 第 {i} 步\n" for i in range(1, 6)),
        "refs": "## 参考文献\n\n" + "".join(f"[{i}] 作者. 标题 (2020) [https://example.org/{i}](https://example.org/{i})\n\n" for i in range(1, 21)),
        "foot": "---\n\n上一篇：[SRE-01](./01-history.md) · [目录](./README.md)",
    }
    parts.update(over)
    return "\n\n".join(parts[k] for k in ("head", "callout", "lead", "figs", "pad", "runbook", "refs", "foot")) + "\n"


class CheckBookTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        book = Path(self.tmp.name) / "book"
        figs = Path(self.tmp.name) / "figures"
        (book / "assets" / "02-slo").mkdir(parents=True)
        for i in range(1, 9):
            (book / "assets" / "02-slo" / f"fig-{i:02d}.svg").write_text("<svg/>")
        (book / "01-history.md").write_text("x")
        (book / "README.md").write_text("x")
        self.book = book
        self.figs = figs
        self.saved = check_book.BOOK
        self.saved_figs = check_book.FIGURES
        check_book.BOOK = book
        check_book.FIGURES = figs

    def tearDown(self):
        check_book.BOOK = self.saved
        check_book.FIGURES = self.saved_figs
        self.tmp.cleanup()

    def run_check(self, text):
        p = self.book / "02-slo.md"
        p.write_text(text, encoding="utf-8")
        return check_book.check_article(p)

    def test_valid_article_passes(self):
        errors, _ = self.run_check(article())
        self.assertEqual(errors, [])

    def test_citation_mismatch_and_uncited_reference(self):
        lead = "## 导读\n\n- 结论[[1]](https://example.org/other)\n"
        errors, _ = self.run_check(article(lead=lead))
        self.assertTrue(any("[[1]] links to" in e for e in errors))
        self.assertTrue(any("reference [2] is never cited" in e for e in errors))

    def test_missing_and_unused_figures(self):
        figs = "![图](assets/02-slo/fig-99.svg)\n"
        errors, _ = self.run_check(article(figs=figs))
        self.assertTrue(any("fig-99.svg does not exist" in e for e in errors))
        self.assertTrue(any("fig-01.svg is not used" in e for e in errors))

    def test_banned_terms_and_stock_phrases(self):
        errors, _ = self.run_check(article(pad="正文。" * 9000 + "我们公司的内网文档。回到主线。"))
        self.assertTrue(any("我们公司" in e for e in errors))
        self.assertTrue(any("内网" in e for e in errors))
        self.assertTrue(any("回到主线" in e for e in errors))

    def test_extra_banned_terms_from_file(self):
        extra = Path(self.tmp.name) / "banned.txt"
        extra.write_text("# one regex per line\nacme\n", encoding="utf-8")
        saved, check_book.BANNED_FILE = check_book.BANNED_FILE, extra
        try:
            errors, _ = self.run_check(article(pad="正文。" * 9000 + "ACME 的系统。每点 1.37 字节。"))
        finally:
            check_book.BANNED_FILE = saved
        self.assertEqual(sum("banned term" in e for e in errors), 1)

    def test_banned_terms_inside_code_are_ignored(self):
        errors, _ = self.run_check(article(pad="正文。" * 9000 + "\n```\n内网\n```\n"))
        self.assertEqual(errors, [])

    def test_runbook_needs_checklist(self):
        errors, _ = self.run_check(article(runbook="## 11. Runbook\n\n- 只有一条\n"))
        self.assertTrue(any("Runbook has 0" in e for e in errors))

    def test_runbook_section_is_the_last_heading_naming_it(self):
        pad = "## 第 1 章 · Runbook 本来是给人看的\n\n" + "正文。" * 9000
        errors, _ = self.run_check(article(pad=pad))
        self.assertEqual(errors, [])

    def test_heading_number_must_match_file(self):
        errors, _ = self.run_check(article(head="# SRE-03｜地基｜错号"))
        self.assertTrue(any("does not match file name" in e for e in errors))

    def test_inline_math_needs_backticks(self):
        errors, _ = self.run_check(article(pad="正文。" * 9000 + "\n\n乘积 $0.999^{10}$ 约 99%。\n\n合法 $`0.99^{100}`$。"))
        self.assertEqual(sum("inline math" in e for e in errors), 1)

    def test_display_math_without_backticks(self):
        errors, _ = self.run_check(article(pad="正文。" * 9000 + "\n\n$$`x = 1`$$\n\n$$y = 2$$"))
        self.assertEqual(sum("display math" in e for e in errors), 1)

    def test_thin_article(self):
        errors, _ = self.run_check(article(pad="短。"))
        self.assertTrue(any("characters, need at least" in e for e in errors))

    def test_overview_figures_checked(self):
        (self.book / "assets" / "00-overview").mkdir(parents=True)
        (self.figs / "00-overview").mkdir(parents=True)
        (self.book / "assets" / "00-overview" / "fig-01.svg").write_text("<svg/>")
        (self.figs / "00-overview" / "01.json").write_text('{"title": "正确标题"}', encoding="utf-8")
        p = self.book / "README.md"
        p.write_text("# SRE-00｜索引｜总览\n\n![错误标题](assets/00-overview/fig-01.svg)\n", encoding="utf-8")
        errors, _ = check_book.check_index(p)
        self.assertTrue(any("!= spec title" in e for e in errors))
        p.write_text("# SRE-00｜索引｜总览\n\n![正确标题](assets/00-overview/fig-01.svg)\n", encoding="utf-8")
        errors, _ = check_book.check_index(p)
        self.assertEqual(errors, [])


if __name__ == "__main__":
    unittest.main()
