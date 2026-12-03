"""AI 划重点：模型给的原话要能在原页上逐字找到，定位成和手动划线一样的页内矩形。"""
import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from yomiori.chat import smart_marks
from yomiori.library.store import Workspace

LINE1 = "We propose a simple method that improves accuracy."
LINE2 = "It reaches 92.5% on the benchmark."


def chars(lines):
    """每行一串字符框：行高 0.02，从 y=0.1 起，每字宽 0.01"""
    out = []
    for row, text in enumerate(lines):
        y0 = 0.1 + row * 0.03
        for col, ch in enumerate(text):
            if ch == " ":
                continue
            x0 = 0.1 + col * 0.01
            out.append([ch, round(x0, 4), round(y0, 4), round(x0 + 0.009, 4), round(y0 + 0.02, 4)])
    return out


def make_paper(root: Path, pages: dict[int, list[str]]):
    extract = root / "extract"
    extract.mkdir(parents=True)
    for n, lines in pages.items():
        (extract / f"page-{n:03d}.chars.json").write_text(json.dumps(chars(lines)), encoding="utf-8")
        (extract / f"page-{n:03d}.txt").write_text("\n".join(lines), encoding="utf-8")
    (root / "paper.json").write_text(json.dumps({"meta": {"title_en": "A Paper", "pages": [{"n": n} for n in pages]}, "blocks": []}), encoding="utf-8")


class LocateTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        make_paper(self.root, {1: [LINE1, LINE2], 2: ["References", "[1] Someone. 2020."]})
        self.extract = self.root / "extract"

    def tearDown(self):
        self.tmp.cleanup()

    def test_exact_quote_spanning_two_lines_gets_one_rect_per_line(self):
        hit = smart_marks.locate(self.extract, "improves accuracy. It reaches 92.5%", 1, {1, 2}, {})
        self.assertIsNotNone(hit)
        page, rects = hit
        self.assertEqual(page, 1)
        self.assertEqual(len(rects), 2)
        for l, t, w, h in rects:
            self.assertTrue(0 <= l <= 1 and 0 <= t <= 1 and w > 0 and h > 0)
        self.assertLess(rects[0][1], rects[1][1])

    def test_quote_is_found_on_the_next_page_and_case_and_punctuation_do_not_matter(self):
        hit = smart_marks.locate(self.extract, "references", 1, {1, 2}, {})
        self.assertEqual(hit[0], 2)

    def test_reworded_middle_is_accepted_only_for_long_quotes(self):
        quote = "We propose a simple approach that improves accuracy."
        self.assertIsNotNone(smart_marks.locate(self.extract, quote, 1, {1, 2}, {}))
        self.assertIsNone(smart_marks.locate(self.extract, "a novel method", 1, {1, 2}, {}))

    def test_candidates_drop_invented_and_elided_quotes(self):
        raw = {"marks": [
            {"page": 1, "pen": "highlight", "color": "yellow", "quote": LINE1, "why": "主张"},
            {"page": 1, "pen": "underline", "color": "green", "quote": "92.5%", "why": "数据"},
            {"page": 1, "pen": "highlight", "color": "blue", "quote": "We propose … accuracy."},
            {"page": 1, "pen": "highlight", "color": "pink", "quote": "This sentence is not in the paper at all."},
            {"page": 1, "pen": "weird", "color": "purple", "quote": "It reaches 92.5% on the benchmark."},
        ]}
        found = smart_marks._candidates(raw, self.extract, {1}, {1, 2}, {})
        self.assertEqual([c["quote"] for c in found], [LINE1, "92.5%", LINE2])
        self.assertEqual(found[1]["pen"], "underline")
        self.assertEqual(found[1]["label"], "数据指标")
        self.assertEqual((found[2]["pen"], found[2]["color"]), ("highlight", "yellow"))  # 不认识的笔和颜色回到默认

    def test_references_and_later_pages_are_not_sent(self):
        make_paper(self.root / "b", {1: [LINE1], 2: ["Intro text " * 20, "References", "[1] A. 2020."], 3: ["Appendix " * 30]})
        chunks = smart_marks._chunks(self.root / "b" / "extract", [1, 2, 3])
        text = " ".join(t for chunk in chunks for _, t in chunk)
        self.assertNotIn("References", text)
        self.assertNotIn("Appendix", text)

    def test_overlap_with_existing_marks_is_detected(self):
        rects = smart_marks.locate(self.extract, LINE1, 1, {1}, {})[1]
        self.assertTrue(smart_marks._covered(1, rects, [(1, rects)]))
        self.assertFalse(smart_marks._covered(2, rects, [(1, rects)]))


class RunTest(unittest.TestCase):
    def test_run_saves_candidates_without_touching_reader_and_marks_status(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            make_paper(root, {1: [LINE1, LINE2]})
            ws = Workspace(root)
            # 读者已经划过第二行：同一处不再建议
            rects = smart_marks.locate(root / "extract", LINE2, 1, {1}, {})[1]
            ws.apply_reader_ops([{"op": "note", "note": {"id": "n1", "kind": "highlight", "quote": LINE2, "pdf": {"page": 1, "rects": rects},
                                                         "updated": "2026-12-01T00:00:00Z"}}])
            reply = json.dumps({"marks": [{"page": 1, "pen": "highlight", "color": "yellow", "quote": LINE1, "why": "核心"},
                                          {"page": 1, "pen": "highlight", "color": "green", "quote": LINE2, "why": "结果"}]})
            prompts = []
            with mock.patch.object(smart_marks.chat_models, "engine_cfg", return_value=({"engine": "openai", "openai": {}}, {"label": "m"})), \
                    mock.patch.object(smart_marks.chat_models, "label", return_value="测试模型"), \
                    mock.patch.object(smart_marks.engines, "run", side_effect=lambda cfg, text, cwd, cancel=None: prompts.append(text) or reply):
                started = smart_marks.start(ws, {"intensity": "concise", "focus": "实验"})
                self.assertEqual(started["state"], "running")
                for _ in range(400):  # CI 机器慢：最多等 20 秒，等后台线程完全退出
                    if smart_marks.load(ws)["state"] != "running" and not smart_marks.busy():
                        break
                    time.sleep(0.05)
            data = smart_marks.load(ws)
            self.assertEqual(data["state"], "done")
            self.assertEqual([c["quote"] for c in data["candidates"]], [LINE1])
            self.assertIn("实验", prompts[0])
            self.assertIn(LINE1, prompts[0])
            self.assertEqual(len(ws.load("reader")["notes"]), 1)  # 候选不写 reader.json
            cid = data["candidates"][0]["id"]
            self.assertEqual(smart_marks.mark(ws, {"ids": [cid], "status": "accepted"})["candidates"][0]["status"], "accepted")
            self.assertEqual(smart_marks.mark(ws, {"clear": True})["candidates"], [])
            self.assertFalse(smart_marks.busy())

    def test_paper_without_pdf_text_is_refused(self):
        with tempfile.TemporaryDirectory() as d:
            ws = Workspace(Path(d))
            (Path(d) / "paper.json").write_text(json.dumps({"meta": {}, "blocks": []}), encoding="utf-8")
            with self.assertRaises(ValueError):
                smart_marks.start(ws, {})


if __name__ == "__main__":
    unittest.main()
