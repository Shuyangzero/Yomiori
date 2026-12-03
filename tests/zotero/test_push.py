import json
import tempfile
import threading
import unittest
import xml.etree.ElementTree as ET
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import MagicMock, patch
from urllib.parse import unquote, urlparse

from yomiori.library.library import Library
from yomiori.library.store import write_json_atomic
from yomiori.zotero import push
from tests.zotero.fake_zotero import FakeZotero, pdf_bytes

NS = {"rdf": "http://www.w3.org/1999/02/22-rdf-syntax-ns#", "z": "http://www.zotero.org/namespaces/export#",
      "dc": "http://purl.org/dc/elements/1.1/", "dcterms": "http://purl.org/dc/terms/", "bib": "http://purl.org/net/biblio#",
      "foaf": "http://xmlns.com/foaf/0.1/", "link": "http://purl.org/rss/1.0/modules/link/",
      "prism": "http://prismstandard.org/namespaces/1.2/basic/"}
RES = "{%s}resource" % NS["rdf"]
ABOUT = "{%s}about" % NS["rdf"]


class NowThread:
    def __init__(self, target, args=(), daemon=None, name=None):
        self.target, self.args = target, args

    def start(self):
        self.target(*self.args)


class FakeConnector:
    """Zotero 的本地接口：只回 ping 和 import，记下收到的导入内容。"""

    def __init__(self):
        self.bodies, self.headers = [], []
        me = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                self.send_response(200 if self.path == "/connector/ping" else 404)
                self.end_headers()
                self.wfile.write(b"Zotero is running")

            def do_POST(self):
                body = self.rfile.read(int(self.headers["Content-Length"]))
                me.bodies.append(body.decode("utf-8"))
                me.headers.append(dict(self.headers))
                self.send_response(201)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(json.dumps([{"title": "x"}] * body.count(b"<bib:Document")).encode())

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.host = f"http://127.0.0.1:{self.server.server_address[1]}"

    def close(self):
        self.server.shutdown()
        self.server.server_close()


class PushTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "lib").mkdir()
        self.app = MagicMock()
        self.app.lib = Library(self.root / "lib")
        lib = self.app.lib
        a, _ = lib.create_from_pdf(pdf_bytes("A"), "a.pdf", meta={"title_en": "Attention Is All You Need Again", "authors": "Ada Lovelace, 张三",
                                                                 "year": "2017", "venue": "NeurIPS", "doi": "https://doi.org/10.1/abc"})
        a.patch_item({"tags": ["ML/Transformers", "必读"], "labels": ["期刊论文"]})
        write_json_atomic(a.reader_path, {"paper_note": {"body": "第一段 <重要>\n\n第二段"}, "notes": {}})
        b, _ = lib.create_from_pdf(pdf_bytes("B"), "b.pdf", meta={"title_en": "A Preprint About Scaling Laws", "arxiv": "arXiv:2411.00640v1 [stat.AP]"})
        c, _ = lib.create_from_pdf(pdf_bytes("C"), "c.pdf", meta={"title_en": "Something Already In Zotero", "zotero_type": "book"})
        self.ids = {"a": a.id, "b": b.id, "c": c.id}

    def parse(self, xml):
        root = ET.fromstring(xml)
        return root, {el.get(ABOUT): el for el in root}

    def test_rdf_has_collections_pdfs_notes_and_fields(self):
        papers = push.collect(self.app.lib)
        xml = push.rdf(papers, lambda n, p: p.pdf.as_uri(), "Yomiori 导入")
        root, by = self.parse(xml)
        docs = {d.find("dc:title", NS).text: d for d in root.findall("bib:Document", NS)}
        self.assertEqual(len(docs), 3)
        a = docs["Attention Is All You Need Again"]
        self.assertEqual(a.find("z:itemType", NS).text, "conferencePaper")
        self.assertEqual(a.find("prism:publicationName", NS).text, "NeurIPS")
        self.assertIn("DOI 10.1/abc", [i.text for i in a.findall("dc:identifier", NS)])
        self.assertEqual([s.text for s in a.findall("dc:subject", NS)], ["期刊论文"])
        people = a.findall("bib:authors/rdf:Seq/rdf:li/foaf:Person", NS)
        self.assertEqual([(p.findtext("foaf:surname", None, NS), p.findtext("foaf:givenName", None, NS)) for p in people],
                         [("Lovelace", "Ada"), ("张三", None)])
        att = by[a.find("link:link", NS).get(RES)]
        self.assertEqual(att.tag, "{%s}Attachment" % NS["z"])
        self.assertTrue(Path(unquote(urlparse(att.find("rdf:resource", NS).get(RES)).path).lstrip("/")).name.endswith(".pdf"))
        memo = by[a.find("dcterms:isReferencedBy", NS).get(RES)]
        html = memo.find("rdf:value", NS).text
        self.assertIn("&lt;重要&gt;", html)  # 笔记是 HTML，正文里的尖括号要转义
        self.assertEqual(push._note_html("**一句话**：a\n- x\n- *y* `z`\n\n第二段"),
                         "<p><strong>一句话</strong>：a</p><ul><li>x</li><li><em>y</em> <code>z</code></li></ul><p>第二段</p>")

        b = docs["A Preprint About Scaling Laws"]
        self.assertEqual(b.find("z:itemType", NS).text, "preprint")
        self.assertEqual(b.find("dc:publisher", NS).text, "arXiv")
        self.assertIn("arXiv: 2411.00640", b.find("dc:description", NS).text)
        self.assertEqual(docs["Something Already In Zotero"].find("z:itemType", NS).text, "book")

        cols = {c.find("dc:title", NS).text: c for c in root.findall("z:Collection", NS)}
        kids = lambda c: [by[h.get(RES)] for h in c.findall("dcterms:hasPart", NS)]  # noqa: E731
        name = lambda e: e.find("dc:title", NS).text  # noqa: E731
        top = cols["Yomiori 导入"]
        self.assertEqual(sorted(name(k) for k in kids(top)), sorted(["A Preprint About Scaling Laws", "Something Already In Zotero", "ML", "必读"]))
        self.assertEqual([name(k) for k in kids(cols["ML"])], ["Transformers"])
        self.assertEqual([name(k) for k in kids(cols["Transformers"])], ["Attention Is All You Need Again"])
        self.assertEqual([name(k) for k in kids(cols["必读"])], ["Attention Is All You Need Again"])

    def test_push_sends_one_import_and_skips_what_zotero_has(self):
        z = FakeZotero(self.root / "Zotero")
        z.item(title="Something already in Zotero!")  # 标题只差大小写和标点，也算已有
        z.close()
        fake = FakeConnector()
        self.addCleanup(fake.close)
        with patch.object(push, "HOST", fake.host), patch.object(push.threading, "Thread", NowThread), \
                patch.object(push.locate, "candidates", return_value=[{"path": str(z.root), "base": ""}]):
            p = push.Push(self.app)
            self.assertTrue(p.info()["zotero_running"])
            p.start()
        self.assertEqual(p.status["state"], "done", p.status)
        self.assertEqual((p.status["sent"], p.status["pdfs"], p.status["skipped"]), (2, 2, 1))
        self.assertEqual(len(fake.bodies), 1)
        self.assertNotIn("Something Already In Zotero", fake.bodies[0])
        self.assertIn("file:///", fake.bodies[0])
        self.assertTrue(fake.headers[0]["Content-Type"].startswith("application/rdf+xml"))
        self.assertFalse(fake.headers[0]["User-Agent"].startswith("Mozilla/"))  # 像浏览器的请求会被 Zotero 拒掉

    def test_push_only_selected_ids(self):
        fake = FakeConnector()
        self.addCleanup(fake.close)
        with patch.object(push, "HOST", fake.host), patch.object(push.threading, "Thread", NowThread), \
                patch.object(push.locate, "candidates", return_value=[]):
            p = push.Push(self.app)
            p.start([self.ids["b"]])
        self.assertEqual(p.status["sent"], 1)
        self.assertIn("Scaling Laws", fake.bodies[0])

    def test_start_without_zotero_says_so(self):
        with patch.object(push, "HOST", "http://127.0.0.1:9"):
            with self.assertRaisesRegex(ValueError, "Zotero"):
                push.Push(self.app).start()

    def test_package_copies_pdfs_with_relative_paths(self):
        out = self.root / "out"
        out.mkdir()
        r = push.Push(self.app).package(str(out))
        self.assertEqual((r["papers"], r["pdfs"]), (3, 3))
        folder = Path(r["path"])
        root, _ = self.parse((folder / "Yomiori.rdf").read_text("utf-8"))
        paths = [a.find("rdf:resource", NS).get(RES) for a in root.findall("z:Attachment", NS)]
        self.assertEqual(len(paths), 3)
        for rel in paths:
            self.assertTrue(rel.startswith("files/"))
            self.assertTrue((folder / rel).read_bytes().startswith(b"%PDF"))
        self.assertNotEqual(push.Push(self.app).package(str(out))["path"], r["path"])  # 再导一次不覆盖上次的


if __name__ == "__main__":
    unittest.main()
