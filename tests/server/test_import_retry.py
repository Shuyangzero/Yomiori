import argparse
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from pypdf import PdfWriter

from yomiori.app import cli
from yomiori.library.library import Library
from yomiori.server.server import Handler
from yomiori.library.store import write_json_atomic


class ImportRetryTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.pdf = self.root / "test.pdf"
        writer = PdfWriter()
        writer.add_blank_page(width=60, height=80)
        writer.write(self.pdf)
        self.lib = Library(self.root / "lib")
        self.ws, _ = self.lib.create_from_pdf(self.pdf.read_bytes(), self.pdf.name)

    def test_reimport_after_cli_prepare_failure_retries(self):
        args = argparse.Namespace(source=str(self.pdf), no_translate=True)
        with patch.object(cli, "lib", return_value=self.lib), patch.object(cli, "out"), \
                patch("yomiori.translate.translate.prepare", side_effect=OSError("missing native library")):
            with self.assertRaises(OSError):
                cli.cmd_import(args)
        with patch.object(cli, "lib", return_value=self.lib), patch.object(cli, "out"), \
                patch("yomiori.translate.translate.prepare") as prepare:
            cli.cmd_import(args)
        prepare.assert_called_once()

    def test_api_retries_incomplete_entry_but_skips_active_and_prepared(self):
        handler = object.__new__(Handler)
        handler.app = types.SimpleNamespace(jobs=Mock())
        handler._json = lambda code, obj: obj
        for state, prepared, expected in [("error", False, True), ("cancelled", False, True),
                                          ("queued", False, False), ("running", False, False), ("done", True, False)]:
            with self.subTest(state=state):
                paper = self.ws.load("paper")
                paper["meta"]["pages"] = [{"n": 1}] if prepared else []
                write_json_atomic(self.ws.paper_path, paper)
                write_json_atomic(self.ws.root / "job.json", {"state": state})
                handler.app.jobs.reset_mock()
                result = handler._import_result(self.ws, False, False, "range:1-1")
                self.assertFalse(result["new"])
                self.assertEqual(result["queued"], expected)
                self.assertEqual(handler.app.jobs.enqueue.call_count, int(expected))
                if expected:
                    handler.app.jobs.enqueue.assert_called_with(self.ws, translate_after=False, scope="range:1-1", read=False, model="", translation_extra="")


class SimultaneousImportTest(unittest.TestCase):
    """同一个 PDF 同时上传两次（批量 curl 导入时常见）：两个请求都要正常返回，不能有一个报“已有任务在排队”。"""

    def setUp(self):
        import queue
        import threading
        from yomiori.server.jobs import Jobs
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        writer = PdfWriter()
        writer.add_blank_page(width=60, height=80)
        pdf = Path(tmp.name) / "same.pdf"
        writer.write(pdf)
        self.data = pdf.read_bytes()
        self.lib = Library(Path(tmp.name) / "lib")
        queue_owner = types.SimpleNamespace(lock=threading.Lock(), bulk=queue.Queue())
        self.queued = queue_owner.bulk
        jobs = types.SimpleNamespace(enqueue=lambda ws, **kw: Jobs.enqueue(queue_owner, ws, **kw))
        self.handler = object.__new__(Handler)
        self.handler.app = types.SimpleNamespace(jobs=jobs)
        self.handler._json = lambda code, obj: obj

    def test_both_requests_succeed_and_the_paper_is_queued_once(self):
        first, first_fresh = self.lib.create_from_pdf(self.data, "same.pdf")   # 请求 A 建好了条目……
        second, second_fresh = self.lib.create_from_pdf(self.data, "same.pdf")  # ……请求 B 看到条目已在
        self.assertEqual((first_fresh, second_fresh), (True, False))
        b = self.handler._import_result(second, second_fresh, False, None)  # B 先排上了整理任务
        a = self.handler._import_result(first, first_fresh, False, None)    # A 再排：不能报错
        self.assertEqual((a["id"], a["new"]), (first.id, True))
        self.assertEqual((b["id"], b["new"]), (first.id, False))
        self.assertEqual(self.queued.qsize(), 1)
        self.assertEqual(first.load("job")["state"], "queued")
