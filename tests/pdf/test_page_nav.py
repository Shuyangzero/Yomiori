"""Bookmarks, links and figure pages of a paper read directly as PDF (yomiori.pdf.page_nav)."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from pypdf import PdfWriter
from pypdf.annotations import Link
from pypdf.generic import Fit

from tests.pdf.test_figure_geometry import make_pdf
from yomiori.library.store import Workspace
from yomiori.pdf import page_nav

W, H = 500, 700  # page size of make_pdf


def add_navigation(writer: PdfWriter) -> None:
    """Three bookmarks (one nested) and, on page 1, a link into page 3 and a link to a web page.
    Shared with scripts/preview_pdf_fixture.py so the browser test clicks the same links."""
    writer.add_outline_item(title="1 Introduction", page_number=0, fit=Fit.xyz(top=H))
    results = writer.add_outline_item(title="2 Results", page_number=1, fit=Fit.xyz(top=H * (1 - .43)))
    writer.add_outline_item(title="2.1 Robustness", page_number=2, parent=results, fit=Fit.xyz(top=H * (1 - .10)))
    writer.add_annotation(0, Link(rect=(120, 515, 176, 528), target_page_index=2, fit=Fit.xyz(top=H * (1 - .10))))
    writer.add_annotation(0, Link(rect=(196, 515, 232, 528), url="https://example.org/charts"))


def make_paper(path: Path, navigation=True, extra_links=()) -> None:
    parts = []
    for i, words in enumerate([[("Details are in Section 2.1 and online.", .10, .26)],
                               [("Figure 1. Cumulative returns.", .10, .43)],
                               [("Results hold for a zebra quokka sample.", .10, .10)]]):
        part = path.parent / f"part-{i}.pdf"
        make_pdf(part, words=words)
        parts.append(part)
    writer = PdfWriter()
    for part in parts:
        writer.append(str(part))
    if navigation:
        add_navigation(writer)
    for rect, url in extra_links:
        writer.add_annotation(1, Link(rect=rect, url=url))
    with open(path, "wb") as fh:
        writer.write(fh)


class PageNavTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.pdf = self.dir / "source.pdf"

    def test_bookmarks_become_the_outline_with_page_and_position(self):
        make_paper(self.pdf)
        outline = page_nav.extract(self.pdf)["outline"]
        self.assertEqual([(m["title"], m["level"], m["page"]) for m in outline],
                         [("1 Introduction", 0, 1), ("2 Results", 0, 2), ("2.1 Robustness", 1, 3)])
        self.assertEqual([round(m["top"], 2) for m in outline], [0, .43, .10])
        self.assertEqual(page_nav.section_pages(outline), {"1": [1, 0.0], "2": [2, .43], "2.1": [3, .1]})

    def test_links_carry_their_box_and_where_they_go(self):
        make_paper(self.pdf)
        links = page_nav.extract(self.pdf)["links"]
        self.assertEqual(list(links), ["1"])
        inside, web = links["1"]
        self.assertEqual((inside["page"], inside["top"]), (3, .1))
        self.assertNotIn("url", inside)
        self.assertEqual(web["url"], "https://example.org/charts")
        for got, want in zip(inside["rect"], [120 / W, (H - 528) / H, 56 / W, 13 / H]):
            self.assertAlmostEqual(got, want, places=3)

    def test_only_web_and_mail_links_are_kept(self):
        make_paper(self.pdf, navigation=False, extra_links=[((50, 50, 90, 60), "javascript:alert(1)"),
                                                            ((50, 70, 90, 80), "mailto:someone@example.org")])
        self.assertEqual([link["url"] for link in page_nav.extract(self.pdf)["links"]["2"]], ["mailto:someone@example.org"])

    def test_a_pdf_without_bookmarks_or_links(self):
        make_paper(self.pdf, navigation=False)
        self.assertEqual(page_nav.extract(self.pdf), {"outline": [], "links": {}})

    def test_figure_pages_come_from_captions_not_mentions(self):
        extract = self.dir / "extract"
        extract.mkdir()
        pages = {1: "Figure 2 plots returns.\nTable 3 reports the results.",
                 2: "Some text\nFigure 2 Cumulative Log Returns\nTable A.1: Summary",
                 3: "Figure 2 Cumulative Log Returns (continued)\nTable 3. Portfolio returns\nFig. 4 – Maps"}
        for n, text in pages.items():
            (extract / f"page-{n:03d}.txt").write_text(text, encoding="utf-8")
        self.assertEqual(page_nav.figure_pages(self.dir), {"fig": {"2": 2, "4": 3}, "tab": {"A.1": 2, "3": 3}})

    def test_ensure_reads_the_pdf_once_and_papers_without_one_get_nothing(self):
        root = self.dir / "paper"
        (root / "extract").mkdir(parents=True)
        (root / "paper.json").write_text(json.dumps({"meta": {}, "blocks": []}), encoding="utf-8")
        ws = Workspace(root)
        self.assertEqual(page_nav.ensure(ws)["outline"], [])
        make_paper(root / "source.pdf")
        first = page_nav.ensure(ws)
        self.assertEqual(len(first["outline"]), 3)
        self.assertTrue((root / "extract" / "pdf-nav.json").is_file())
        with mock.patch.object(page_nav, "extract", side_effect=AssertionError("read again")):
            self.assertEqual(page_nav.ensure(ws)["links"], first["links"])

    def test_a_broken_pdf_still_opens(self):
        root = self.dir / "paper"
        root.mkdir()
        (root / "paper.json").write_text(json.dumps({"meta": {}, "blocks": []}), encoding="utf-8")
        (root / "source.pdf").write_bytes(b"%PDF-1.4 not really")
        nav = page_nav.ensure(Workspace(root))
        self.assertEqual((nav["outline"], nav["links"]), ([], {}))


if __name__ == "__main__":
    unittest.main()
