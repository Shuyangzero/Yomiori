import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from pypdf import PdfWriter

from yomiori.chat import category_suggestions
from yomiori.library import filing
from yomiori.library.library import Library

DOI = "10.1109/TFUZZ.2025.3610701"
RECORD = {"title": "CausalSeqGNN: Causal Sequential Graph Networks", "authors": ["A. Author", "B. Author"],
          "year": 2025, "date": "2025-09-20", "venue": "IEEE Transactions on Fuzzy Systems", "venue_type": "journal",
          "type": "article", "doi": DOI.lower(), "landing": "https://doi.org/" + DOI.lower()}
JOURNAL_RULE = [{"id": "j", "name": "期刊论文", "enabled": True, "match": "all",
                 "conditions": [{"field": "kind", "op": "is", "value": "journal"}], "labels": ["期刊论文"]}]


def blank_pdf(width=60):
    path = Path(tempfile.mkdtemp()) / "p.pdf"
    writer = PdfWriter()
    writer.add_blank_page(width=width, height=80)
    writer.write(path)
    return path.read_bytes()


class FilingTest(unittest.TestCase):
    """拖进来的 PDF 抽完文字后：按 DOI 补文献类型和题录、并掉同一篇的“待补全文”条目、跑自动标签规则。"""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.lib = Library(Path(tmp.name) / "library")
        self.ws, _ = self.lib.create_from_pdf(blank_pdf(), "CausalSeqGNN.pdf")
        (self.ws.root / "extract").mkdir()
        (self.ws.root / "extract" / "page-001.txt").write_text(
            f"IEEE TRANSACTIONS ON FUZZY SYSTEMS\nDigital Object Identifier {DOI}\nCausalSeqGNN ...", "utf-8")
        rules = patch("yomiori.library.rules.load", return_value=JOURNAL_RULE)
        rules.start()
        self.addCleanup(rules.stop)

    def card(self, pid="cardcardcard", doi=DOI, source_type="web", **item):
        root = self.lib.root / pid
        root.mkdir()
        (root / "paper.json").write_text(json.dumps({"meta": {"source_type": source_type, "title_en": "CausalSeqGNN"}}), "utf-8")
        (root / "item.json").write_text(json.dumps({
            "added": "2026-12-01T10:00:00+08:00", "tags": ["量价时序模型/CNN、图网络及其他"],
            "labels": ["期刊论文", "中科院一区", "待补全文"], "status": "reading", "starred": True,
            "meta_override": {"doi": doi, "display_title": "因果序列图网络"}, **item}), "utf-8")
        return root

    def test_doi_lookup_fills_kind_and_bibliography_then_rules_label_it(self):
        with patch("yomiori.discover.scholar.by_doi", return_value=dict(RECORD)) as by_doi:
            filing.after_prepare(self.lib, self.ws)
        by_doi.assert_called_once_with(DOI.lower())
        item, meta = self.ws.load("item"), self.ws.load("paper")["meta"]
        self.assertEqual(item["work_type"], "journal")
        self.assertEqual(item["labels"], ["期刊论文"])
        self.assertEqual((meta["venue"], meta["year"], meta["doi"]), ("IEEE Transactions on Fuzzy Systems", "2025", DOI.lower()))
        self.assertEqual(meta["title_en"], RECORD["title"])  # 文件名占位的题名换成查到的
        self.assertEqual(meta["authors"], "A. Author, B. Author")

    def test_existing_title_and_authors_are_kept(self):
        self.ws.update("paper", lambda p: p["meta"].update(title_en="Real Title", authors="Someone"))
        with patch("yomiori.discover.scholar.by_doi", return_value=dict(RECORD)):
            filing.enrich(self.lib, self.ws)
        meta = self.ws.load("paper")["meta"]
        self.assertEqual((meta["title_en"], meta["authors"]), ("Real Title", "Someone"))

    def test_merges_the_bibliographic_card_with_the_same_doi(self):
        card = self.card()
        with patch("yomiori.discover.scholar.by_doi", return_value=dict(RECORD)):
            filing.after_prepare(self.lib, self.ws)
        item = self.ws.load("item")
        self.assertEqual(item["tags"], ["量价时序模型/CNN、图网络及其他"])
        self.assertEqual(item["labels"], ["期刊论文", "中科院一区"])  # 待补全文去掉
        self.assertEqual((item["status"], item["starred"], item["added"]), ("reading", True, "2026-12-01T10:00:00+08:00"))
        self.assertEqual(item["meta_override"]["display_title"], "因果序列图网络")
        self.assertFalse(card.exists())
        self.assertEqual(len(list((self.lib.root / ".trash").glob("cardcardcard-*"))), 1)

    def test_card_is_found_even_when_the_lookup_fails(self):
        self.card(doi="https://doi.org/" + DOI)
        with patch("yomiori.discover.scholar.by_doi", return_value=None):
            filing.after_prepare(self.lib, self.ws)
        item = self.ws.load("item")
        self.assertNotIn("work_type", item)
        self.assertEqual(item["labels"], ["期刊论文", "中科院一区"])
        self.assertEqual(self.ws.load("paper")["meta"]["doi"], DOI.lower())

    def test_other_papers_and_other_pdfs_are_left_alone(self):
        other = self.card("othercardxyz", doi="10.1000/other")
        pdf, _ = self.lib.create_from_pdf(blank_pdf(70), "same-doi-other-version.pdf")
        pdf.update("paper", lambda p: p["meta"].update(doi=DOI))
        with patch("yomiori.discover.scholar.by_doi", return_value=dict(RECORD)):
            filing.after_prepare(self.lib, self.ws)
        self.assertTrue(other.exists())
        self.assertTrue(pdf.root.exists())
        self.assertEqual(self.ws.load("item")["tags"], [])

    def test_no_identifier_means_no_lookup(self):
        (self.ws.root / "extract" / "page-001.txt").write_text("A paper without identifiers", "utf-8")
        with patch("yomiori.discover.scholar.by_doi") as by_doi:
            filing.after_prepare(self.lib, self.ws)
        by_doi.assert_not_called()
        self.assertNotIn("labels", self.ws.load("item"))

    def test_arxiv_preprint(self):
        (self.ws.root / "extract" / "page-001.txt").write_text("arXiv:2411.00640v2 [cs.LG] 3 Nov 2024", "utf-8")
        rec = {"title": "Some preprint", "venue": "arXiv", "type": "preprint", "doi": "10.48550/arxiv.2411.00640", "year": 2024}
        with patch("yomiori.discover.scholar.by_doi", return_value=rec) as by_doi:
            filing.enrich(self.lib, self.ws)
        by_doi.assert_called_once_with("10.48550/arXiv.2411.00640")
        self.assertEqual(self.ws.load("item")["work_type"], "preprint")
        self.assertEqual(self.ws.load("paper")["meta"]["arxiv"], "arXiv:2411.00640")

    def test_already_typed_items_are_not_looked_up_again(self):
        self.ws.update("item", lambda i: i.update(work_type="conference"))
        with patch("yomiori.discover.scholar.by_doi") as by_doi:
            filing.enrich(self.lib, self.ws)
        by_doi.assert_not_called()

    def test_lookup_errors_do_not_stop_the_import(self):
        with patch("yomiori.discover.scholar.by_doi", side_effect=OSError("offline")):
            filing.after_prepare(self.lib, self.ws)
        self.assertEqual(self.ws.load("paper")["meta"]["doi"], DOI.lower())


class ImportJobTest(unittest.TestCase):
    """导入任务抽完文字后就归档好：/api/import 进来的 PDF 和检索导入一样带上标签、并掉待补全文条目。"""

    def test_prepare_job_files_the_paper(self):
        from yomiori.app import config  # noqa: F401  和应用一样先初始化设置
        from yomiori.server.jobs import Jobs
        with tempfile.TemporaryDirectory() as tmp:
            lib = Library(Path(tmp) / "library")
            ws, _ = lib.create_from_pdf(blank_pdf(), "dropped.pdf")
            FilingTest.card(SimpleNamespace(lib=lib))
            with patch("yomiori.server.jobs.threading.Thread.start"):
                jobs = Jobs(lib)
            jobs.enqueue(ws, translate_after=False)

            def prepare(w):
                (w.root / "extract").mkdir()
                (w.root / "extract" / "page-001.txt").write_text(f"doi: {DOI}", "utf-8")
                w.update("paper", lambda p: p["meta"].update(pages=[{"n": 1}], page_count=1))
            with patch("yomiori.server.jobs.config.load", return_value={"engine": "codex"}), \
                    patch("yomiori.server.jobs.translate.prepare", side_effect=prepare), \
                    patch("yomiori.library.rules.load", return_value=JOURNAL_RULE), \
                    patch("yomiori.chat.category_suggestions.prefs.load", return_value={}), \
                    patch("yomiori.discover.scholar.by_doi", return_value=dict(RECORD)):
                jobs._process_bulk(ws.id)
            item = ws.load("item")
            self.assertEqual(ws.load("job")["state"], "done")
            self.assertEqual(item["work_type"], "journal")
            self.assertEqual(item["tags"], ["量价时序模型/CNN、图网络及其他"])
            self.assertEqual(item["labels"], ["期刊论文", "中科院一区"])
            self.assertEqual([x.id for x in lib.all()], [ws.id])


class ImportSuggestionTest(unittest.TestCase):
    """新导入、还没分类的论文：开着开关、有模型就在后台出分类建议，等读者确认。"""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.lib = Library(Path(tmp.name) / "library")
        self.ws, _ = self.lib.create_from_pdf(blank_pdf(), "x.pdf")

    def run_import(self, features, cfg=None):
        prefs = {"ui": {"features": features}}
        with patch("yomiori.chat.category_suggestions.prefs.load", return_value=prefs), \
                patch("yomiori.chat.category_suggestions.suggest") as suggest:
            thread = category_suggestions.after_import(self.lib, self.ws, cfg or {"engine": "codex"})
            if thread:
                thread.join(5)
        return thread, suggest

    def test_suggests_when_enabled(self):
        thread, suggest = self.run_import({"category_suggestions": True})
        self.assertIsNotNone(thread)
        suggest.assert_called_once()
        self.assertEqual(suggest.call_args.args[1].root, self.ws.root)

    def test_off_by_default(self):
        thread, suggest = self.run_import({})
        self.assertIsNone(thread)
        suggest.assert_not_called()

    def test_needs_a_model(self):
        thread, suggest = self.run_import({"category_suggestions": True}, {"engine": "none"})
        self.assertIsNone(thread)
        suggest.assert_not_called()

    def test_already_filed_papers_are_skipped(self):
        self.ws.update("item", lambda i: i.update(tags=["已有分类"]))
        thread, suggest = self.run_import({"category_suggestions": True})
        self.assertIsNone(thread)
        suggest.assert_not_called()

    def test_first_page_text_reaches_the_prompt(self):
        (self.ws.root / "extract").mkdir()
        (self.ws.root / "extract" / "page-001.txt").write_text("Graph networks for stock prediction", "utf-8")
        with patch("yomiori.chat.category_suggestions.prefs.load", return_value={}):
            payload = category_suggestions._materials(self.lib, self.ws)
        self.assertIn("Graph networks for stock prediction", payload["paper"]["excerpt"])


if __name__ == "__main__":
    unittest.main()
