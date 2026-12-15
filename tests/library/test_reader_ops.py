import tempfile
import unittest
from pathlib import Path

from yomiori.library.store import Workspace


class ReaderOpsTest(unittest.TestCase):
    def test_deletion_wins_over_delayed_creation_in_both_orders(self):
        note = {"op": "note", "note": {"id": "n1", "body": "旧笔记", "updated": "2026-10-01T00:01:00Z"}}
        delete = {"op": "note_del", "id": "n1", "at": "2026-10-01T00:02:00Z"}
        for ops in [[note, delete], [delete, note]]:
            with self.subTest(ops=ops), tempfile.TemporaryDirectory() as d:
                ws = Workspace(Path(d))
                for op in ops:
                    ws.apply_reader_ops([op])
                self.assertTrue(ws.load("reader")["notes"]["n1"]["deleted"])
                # Explicitly restoring with a newer edit is still possible.
                ws.apply_reader_ops([{**note, "note": {**note["note"], "updated": "2026-10-01T00:03:00Z"}}])
                self.assertFalse(ws.load("reader")["notes"]["n1"].get("deleted", False))

    def test_reading_position_keeps_block_offset_and_ratio(self):
        """回到上次读到的地方要用这三样：哪一块、线在块里的位置、全文比例。"""
        with tempfile.TemporaryDirectory() as d:
            ws = Workspace(Path(d))
            ws.apply_reader_ops([{"op": "progress", "block": "p2", "off": 0.32, "ratio": 0.43, "at": "2026-10-01T00:01:00Z"}])
            self.assertEqual(ws.load("reader")["progress"],
                             {"block": "p2", "off": 0.32, "ratio": 0.43, "at": "2026-10-01T00:01:00Z"})
            # 更早的位置晚到，不覆盖
            ws.apply_reader_ops([{"op": "progress", "block": "p1", "off": 0.9, "ratio": 0.1, "at": "2026-10-01T00:00:00Z"}])
            self.assertEqual(ws.load("reader")["progress"]["block"], "p2")
            # 1.4.2 及以前的操作只带 ratio，照旧能落盘
            ws.apply_reader_ops([{"op": "progress", "block": "p5", "ratio": 0.6, "at": "2026-10-01T00:02:00Z"}])
            self.assertEqual(ws.load("reader")["progress"]["ratio"], 0.6)
            self.assertNotIn("off", ws.load("reader")["progress"])

    def test_ink_strokes_on_pdf_pages_merge_by_time_and_bad_strokes_are_dropped(self):
        stroke = {"id": "ink1", "page": 3, "points": [[0.1, 0.2], [0.30001, 0.4]], "width": 2.6, "color": "#D94B4B"}
        with tempfile.TemporaryDirectory() as d:
            ws = Workspace(Path(d))
            ws.apply_reader_ops([{"op": "ink", "stroke": stroke, "at": "2026-12-01T00:01:00Z"}])
            saved = ws.load("reader")["ink"]["ink1"]
            self.assertEqual((saved["page"], saved["color"], saved["points"][1]), (3, "#d94b4b", [0.3, 0.4]))
            # 擦掉：只留墓碑；更早的同一笔晚到，不复活
            ws.apply_reader_ops([{"op": "ink_del", "id": "ink1", "at": "2026-12-01T00:02:00Z"},
                                 {"op": "ink", "stroke": stroke, "at": "2026-12-01T00:01:30Z"}])
            self.assertEqual(ws.load("reader")["ink"]["ink1"], {"id": "ink1", "deleted": True, "updated": "2026-12-01T00:02:00Z"})
            # 撤销擦除：更新的时间重新写回
            ws.apply_reader_ops([{"op": "ink", "stroke": stroke, "at": "2026-12-01T00:03:00Z"}])
            self.assertNotIn("deleted", ws.load("reader")["ink"]["ink1"])
            for bad in ({**stroke, "id": "b1", "points": [[2, 0]]}, {**stroke, "id": "b2", "color": "red"},
                        {**stroke, "id": "b3", "page": 0}, {**stroke, "id": "b4", "width": 500}, {**stroke, "id": "b5", "points": []}):
                ws.apply_reader_ops([{"op": "ink", "stroke": bad, "at": "2026-12-01T00:04:00Z"}])
            self.assertEqual(sorted(ws.load("reader")["ink"]), ["ink1"])
