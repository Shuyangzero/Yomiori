import json
import tempfile
import unittest
from pathlib import Path

from pypdf import PdfWriter

from yomiori.library.library import Library


def blank_pdf(width=60):
    path = Path(tempfile.mkdtemp()) / "p.pdf"
    writer = PdfWriter()
    writer.add_blank_page(width=width, height=80)
    writer.write(path)
    return path.read_bytes()


class AttachPdfTest(unittest.TestCase):
    """只有网页的条目补上 PDF：归类和题录带到 PDF 条目上，旧条目进回收站。"""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.lib = Library(Path(tmp.name) / "library")
        self.web = self.lib.root / "webwebwebweb"
        self.web.mkdir(parents=True)
        (self.web / "paper.json").write_text(json.dumps({"meta": {
            "source_type": "web", "title_en": "The impact of ESG performances", "authors": "Jing Xu, Wei Wu",
            "date": "2025-03-01", "venue": "International Review of Financial Analysis", "url": "https://example.org/esg",
        }}), "utf-8")
        (self.web / "item.json").write_text(json.dumps({
            "added": "2026-01-01T00:00:00+08:00", "tags": ["文本分析/研报与分析师文本"], "labels": ["期刊论文", "待补全文"],
            "status": "reading", "starred": True, "meta_override": {"display_title": "ESG 与研报可读性"},
        }), "utf-8")

    def test_web_entry_becomes_pdf_entry(self):
        new, fresh = self.lib.attach_pdf("webwebwebweb", blank_pdf(), "esg.pdf")
        self.assertTrue(fresh)
        self.assertTrue((new.root / "source.pdf").exists())
        item = new.load("item")
        self.assertEqual(item["tags"], ["文本分析/研报与分析师文本"])
        self.assertEqual(item["labels"], ["期刊论文"])  # 补上全文后“待补全文”去掉
        self.assertEqual((item["status"], item["starred"], item["added"]), ("reading", True, "2026-01-01T00:00:00+08:00"))
        summary = self.lib.summary(new)
        self.assertEqual(summary["source_type"], "pdf")
        self.assertEqual(summary["display_title"], "ESG 与研报可读性")
        self.assertEqual((summary["title_en"], summary["authors"], summary["year"]), ("The impact of ESG performances", "Jing Xu, Wei Wu", "2025"))
        self.assertEqual((summary["venue"], summary["url"]), ("International Review of Financial Analysis", "https://example.org/esg"))
        self.assertFalse(self.web.exists())
        self.assertEqual(len(list((self.lib.root / ".trash").glob("webwebwebweb-*"))), 1)

    def test_pdf_already_in_library_keeps_its_own_details(self):
        existing, _ = self.lib.create_from_pdf(blank_pdf(70), "already.pdf")
        existing.patch_item({"tags": ["量价时序模型"], "meta_override": {"display_title": "库里原来的名字"}})
        new, fresh = self.lib.attach_pdf("webwebwebweb", blank_pdf(70), "again.pdf")
        self.assertFalse(fresh)
        self.assertEqual(new.id, existing.id)
        item = new.load("item")
        self.assertEqual(item["tags"], ["量价时序模型", "文本分析/研报与分析师文本"])
        self.assertEqual(item["meta_override"], {"display_title": "库里原来的名字"})
        self.assertFalse(self.web.exists())

    def test_same_pdf_is_refused(self):
        ws, _ = self.lib.create_from_pdf(blank_pdf(90), "a.pdf")
        with self.assertRaises(ValueError):
            self.lib.attach_pdf(ws.id, blank_pdf(90), "a.pdf")
        self.assertTrue(ws.root.exists())

    def test_unknown_entry(self):
        with self.assertRaises(KeyError):
            self.lib.attach_pdf("nonexistent00", blank_pdf(), "x.pdf")


if __name__ == "__main__":
    unittest.main()
