"""Serve a disposable library with one paper read directly as PDF (no parsed blocks).

Three generated pages: body text with an internal and a web link, a captioned figure, and a page with a unique
search phrase; the PDF has bookmarks. Pages are rendered and their characters extracted with the same
code a real import uses, so the reader's text layer, notes, search and gallery
run against real files. Used by tests/browser/pdf-reading.cjs.
"""
import argparse
import json
import logging
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PAPER = "pdf-paper"
BODY = [
    "Technical analysis builds on chart reading and visual memory.",
    "A trader who sees a breakout may recall similar charts.",
    "We train a sparse autoencoder on chart images of stocks.",
    "The retrieved charts predict returns over the next month.",
]


def make_paper_pdf(path: Path) -> None:
    from pypdf import PdfWriter
    from tests.pdf.test_figure_geometry import make_pdf
    from tests.pdf.test_page_nav import add_navigation

    def lines(rows, top):
        return [(text, .10, top + i * .03) for i, text in enumerate(rows)]

    parts = []
    with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
        for i, kwargs in enumerate([
            {"words": [("When Price Charts Rhyme", .10, .08)] + lines(BODY, .14) + [("Details are in Section 2.1 and online.", .10, .26)]},
            {"images": [(.15, .10, .85, .40)], "words": [("Figure 1. Cumulative returns of chart portfolios.", .15, .43)]
             + lines(["The figure shows the long short portfolio returns."], .50)},
            {"words": lines(["Results hold for a zebra quokka sample as well.", "The sparse autoencoder features stay stable."], .10)},
        ]):
            part = Path(tmp) / f"part-{i}.pdf"
            make_pdf(part, **kwargs)
            parts.append(part)
        writer = PdfWriter()
        for part in parts:
            writer.append(str(part))
        add_navigation(writer)  # bookmarks, a link into page 3 and a web link on page 1
        with open(path, "wb") as fh:
            writer.write(fh)


def serve_sample(home: Path, port: int) -> None:
    library = home / "library"
    folder = library / PAPER
    folder.mkdir(parents=True)
    os.environ.update(YOMIORI_HOME=str(home), YOMIORI_LIBRARY=str(library), YOMIORI_SYSTEM_LANG="zh-CN")
    sys.path.insert(0, str(ROOT))
    from yomiori.library.store import empty_discussion, empty_reader
    from yomiori.pdf import pdfwork
    from yomiori.server.launch import serve

    pdf = folder / "source.pdf"
    make_paper_pdf(pdf)
    pages = pdfwork.render_pages(pdf, folder / "pages", scale=1.6)
    pdfwork.extract_text(pdf, folder / "extract")
    paper = {"schema": 2, "meta": {"title_en": "When Price Charts Rhyme", "title_zh": "", "pdf": "source.pdf",
                                    "page_count": len(pages), "pages": pages}, "blocks": []}
    for name, data in {"paper": paper, "reader": empty_reader(), "discussion": empty_discussion()}.items():
        (folder / f"{name}.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    (home / "config.json").write_text(json.dumps({"engine": "none", "auto_translate": False,
        "check_updates": False, "library_dir": str(library)}), encoding="utf-8")
    try:
        serve(port)
    finally:
        logging.shutdown()


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.path.insert(0, str(ROOT))
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=0)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="yomiori-pdf-preview-") as tmp:
        serve_sample(Path(tmp), args.port)
