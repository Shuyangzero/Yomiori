"""Papers read directly as PDF have no parsed paragraphs; library search reads their page text instead."""
import json
import tempfile
import unittest
from pathlib import Path

from yomiori.library.library import Library
from yomiori.library.passage_search import passages, rank
from yomiori.library.store import Workspace


class PagePassagesTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.lib = Path(tmp.name)

    def paper(self, pid, pages, blocks=(), meta=None):
        root = self.lib / pid
        (root / "extract").mkdir(parents=True)
        for n, text in pages.items():
            (root / "extract" / f"page-{n:03d}.txt").write_text(text, encoding="utf-8")
        data = {"schema": 2, "meta": {"title_en": pid, **(meta or {})}, "blocks": list(blocks)}
        (root / "paper.json").write_text(json.dumps(data), encoding="utf-8")
        (root / "reader.json").write_text(json.dumps({"notes": {}}), encoding="utf-8")
        return Workspace(root)

    def test_pages_become_passages_pointing_at_the_page(self):
        ws = self.paper("pdf1", {1: "Chart reading\nwith  memory.", 2: "Sparse autoencoder features.", 10: "Late page."})
        rows = list(passages(ws))
        self.assertEqual([(r.anchor, r.text) for r in rows],
                         [("orig-1", "Chart reading with memory."), ("orig-2", "Sparse autoencoder features."),
                          ("orig-10", "Late page.")])
        self.assertEqual(rank(rows, "sparse autoencoder")[0]["anchor"], "orig-2")

    def test_reference_list_is_left_out(self):
        ws = self.paper("pdf2", {1: "Body text about returns.", 2: "More body.\nReferences\nSmith 2020. Returns.",
                                 3: "Jones 2019. Charts."})
        rows = list(passages(ws))
        self.assertEqual([r.anchor for r in rows], ["orig-1", "orig-2"])
        self.assertNotIn("Smith", " ".join(r.text for r in rows))

    def test_long_pages_split_and_parsed_papers_keep_paragraphs(self):
        ws = self.paper("pdf3", {1: "word " * 400})
        self.assertEqual([r.anchor for r in passages(ws)], ["orig-1", "orig-1", "orig-1"])
        parsed = self.paper("parsed", {1: "page text that must not be used"},
                            blocks=[{"id": "p1", "type": "para", "page": 1, "en": "Paragraph text.", "zh": "段落。"}])
        anchors = {r.anchor for r in passages(parsed)}
        self.assertEqual(anchors, {"p1"})
        web = self.paper("web", {1: "snapshot"}, meta={"source_type": "web"})
        self.assertEqual(list(passages(web)), [])

    def test_library_index_finds_a_pdf_only_paper(self):
        self.paper("pdf4", {1: "Quokka returns are unusual."})
        lib = Library(self.lib)
        rows, empty = lib.passage_index.snapshot(lib)
        self.assertEqual(empty, 0)
        self.assertEqual(rank(rows, "quokka")[0]["paper"], "pdf4")


if __name__ == "__main__":
    unittest.main()
