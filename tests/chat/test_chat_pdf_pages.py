"""Asking about text selected on an original PDF page: the model gets that whole page, plus the usual paper text."""
import json
import tempfile
import unittest
from pathlib import Path

from yomiori.chat import chat
from yomiori.library.store import Workspace


class PdfPageContextTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        (root / "extract").mkdir()
        # Long enough that the paper excerpt clips every page; the page asked about must still come whole.
        self.pages = {n: f"Page {n} begins. " + ("filler words " * 600) + f"Page {n} ends with the key result." for n in range(1, 6)}
        for n, text in self.pages.items():
            (root / "extract" / f"page-{n:03d}.txt").write_text(text, encoding="utf-8")
        (root / "paper.json").write_text(json.dumps({"schema": 2, "meta": {"title_en": "Charts"}, "blocks": []}), encoding="utf-8")
        (root / "reader.json").write_text(json.dumps({"notes": {}}), encoding="utf-8")
        self.ws = Workspace(root)

    def ask(self, refs, scope="selection"):
        first = refs[0] if refs else {}
        return chat.prompt(self.ws, [{"role": "user", "content": "这句什么意思"}], first.get("anchor"), first.get("quote", ""),
                           "openai", refs, context_scope=scope)

    def test_the_selected_page_comes_whole_and_the_paper_still_comes(self):
        text = self.ask([{"anchor": "orig-3", "quote": "the key result"}])
        self.assertIn("读者正在看的第 3 页", text)
        self.assertIn(self.pages[3], text)
        self.assertIn("读者选中的原话：「the key result」", text)
        self.assertIn("PDF 逐页抽出的原文节选", text, "a page selection does not cut the rest of the paper")
        self.assertNotIn(self.pages[2], text)

    def test_several_pages_are_named_by_number(self):
        text = self.ask([{"anchor": "orig-2", "quote": "begins"}, {"anchor": "orig-4", "quote": "ends"}])
        self.assertIn(self.pages[2], text)
        self.assertIn(self.pages[4], text)
        self.assertIn("第 4 页：读者选中「ends」", text)

    def test_paragraph_selections_keep_their_focused_context(self):
        text = self.ask([{"anchor": "p1", "quote": ""}])
        self.assertIn("其余正文未附入", text)
        self.assertNotIn("读者正在看的第", text)

    def test_page_anchors_are_read_strictly(self):
        self.assertEqual(chat._pdf_pages(["orig-2", "orig-2", "b-orig-3", "orig-x", None, "orig-7", "orig-8", "orig-9"]), [2, 7, 8])


if __name__ == "__main__":
    unittest.main()
