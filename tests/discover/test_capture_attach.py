"""取文浏览器给“待补全文”条目补 PDF：打开出版社页面、截到 PDF 后补进原条目。  python -m unittest tests.discover.test_capture_attach"""
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from yomiori.discover import api
from yomiori.discover.capture import Capture
from yomiori.library.library import Library
from tests.library.test_attach_pdf import blank_pdf


class CaptureAttachTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.lib = Library(Path(tmp.name) / "library")
        self.web = self.lib.root / "webwebwebweb"
        self.web.mkdir(parents=True)
        (self.web / "paper.json").write_text(json.dumps({"meta": {
            "source_type": "web", "title_en": "Relation-aware heterogeneous graph network", "authors": "A. Salamai",
            "date": "2026", "venue": "Applied Soft Computing", "url": "https://doi.org/10.1016/j.asoc.2026.114703",
            "doi": "10.1016/j.asoc.2026.114703",
        }}), "utf-8")
        (self.web / "item.json").write_text(json.dumps({
            "added": "2026-01-01T00:00:00+08:00", "tags": ["量价时序模型/CNN、图网络及其他"], "labels": ["期刊论文", "待补全文"],
            "status": "reading", "starred": False,
        }), "utf-8")
        self.app = SimpleNamespace(lib=self.lib, jobs=mock.Mock(), location=mock.Mock())
        self.app.discover = SimpleNamespace(capture=mock.Mock())

    def test_find_pdf_opens_publisher_page_for_this_entry(self):
        out = api.find_pdf(self.app, self.lib.ws("webwebwebweb"))
        self.assertEqual(out["landing"], "https://doi.org/10.1016/j.asoc.2026.114703")
        args, kw = self.app.discover.capture.open.call_args
        self.assertEqual(args[0], "https://doi.org/10.1016/j.asoc.2026.114703")
        self.assertEqual(args[1]["doi"], "10.1016/j.asoc.2026.114703")
        self.assertEqual(kw["attach"], "webwebwebweb")

    def test_find_pdf_needs_a_web_entry_with_a_link(self):
        pdf, _ = self.lib.create_from_pdf(blank_pdf(70), "a.pdf")
        with self.assertRaises(ValueError):
            api.find_pdf(self.app, pdf)
        (self.web / "paper.json").write_text(json.dumps({"meta": {"source_type": "web", "title_en": "x"}}), "utf-8")
        with self.assertRaises(ValueError):
            api.find_pdf(self.app, self.lib.ws("webwebwebweb"))
        self.app.discover.capture.open.assert_not_called()

    def test_captured_pdf_replaces_the_web_entry(self):
        cap = Capture(self.app)
        job = {"rec": {"doi": "10.1016/j.asoc.2026.114703", "title": "Relation-aware heterogeneous graph network"},
               "tags": [], "labels": [], "origin": "capture", "key": "", "attach": "webwebwebweb"}
        cap.pending = {"tab1": job, "tab2": dict(job)}
        cap._import(blank_pdf(), "tab1", "https://pdf.example.org/main.pdf")
        entry = cap.recent[-1]
        self.assertEqual((entry["state"], entry["from"]), ("added", "webwebwebweb"))
        self.assertFalse(self.web.exists())  # 旧的网页条目进了回收站
        item = self.lib.ws(entry["id"]).load("item")
        self.assertEqual(item["tags"], ["量价时序模型/CNN、图网络及其他"])
        self.assertNotIn("待补全文", item["labels"])
        self.assertEqual(cap.pending, {})  # 同一条开的几个标签页都不再等
        self.app.jobs.enqueue.assert_called_once()

    def test_entry_gone_falls_back_to_normal_import(self):
        cap = Capture(self.app)
        cap.pending = {"tab1": {"rec": {"title": ""}, "tags": [], "labels": [], "origin": "capture", "key": "", "attach": "gone00000000"}}
        other, _ = self.lib.create_from_pdf(blank_pdf(90), "other.pdf")
        with mock.patch("yomiori.discover.capture.adder.add_pdf", return_value=(other.id, True)) as add:
            cap._import(blank_pdf(80), "tab1", "https://x/y.pdf")
        add.assert_called_once()
        self.assertEqual(cap.recent[-1]["id"], other.id)
        self.assertTrue(self.web.exists())


if __name__ == "__main__":
    unittest.main()
