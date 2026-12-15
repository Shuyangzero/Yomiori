"""直接读 PDF 时框选吸附用的图、表、公式范围，不依赖模型。"""
import tempfile
import unittest
from pathlib import Path

from yomiori.pdf import visual_regions

from .test_figure_geometry import make_pdf


class VisualRegionsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.pdf = self.root / "source.pdf"
        make_pdf(
            self.pdf,
            images=[(.15, .10, .85, .40)],
            paths=[(.12, .58, .88, .5807), (.12, .61, .88, .6107), (.12, .70, .88, .7007)],  # 三线表的细线
            words=[
                ("Figure 1. A plotted result.", .15, .43),
                ("Table 2: Main numbers", .12, .55),
                ("model 0.91 0.88", .14, .65),
                ("x = y + z", .35, .80),
                ("(3)", .84, .80),
                ("Figure 1 shows that the method works well on every benchmark we tried here.", .10, .90),
            ])

    def tearDown(self):
        self.tmp.cleanup()

    def test_finds_figure_table_and_numbered_equation(self):
        regions = visual_regions.page_regions(self.root, self.pdf, 1)
        kinds = {(r["kind"], r["num"]) for r in regions}
        self.assertIn(("figure", "1"), kinds)
        self.assertIn(("table", "2"), kinds)
        self.assertIn(("formula", "3"), kinds)
        figure = next(r for r in regions if r["kind"] == "figure")
        # 图连题注一起，但不吞掉下面的表
        self.assertLess(figure["box"][1], .11)
        self.assertGreater(figure["box"][3], .40)
        self.assertLess(figure["box"][3], .5)
        table = next(r for r in regions if r["kind"] == "table")
        self.assertGreater(table["box"][3], .69)
        # 正文里的“Figure 1 shows …”不算题注
        self.assertEqual(sum(r["kind"] == "figure" for r in regions), 1)

    def test_caption_stops_where_body_text_starts(self):
        # DPO 第 2 页：9pt 题注之后隔一小段接 10pt 正文，正文不算进图的范围
        def line(y, size):
            return {"box": [.18, y, .82, y + .0114], "words": [{"size": size}], "text": ""}
        lines = [line(.20 + i * .0126, 8.97) for i in range(5)] + [line(.2732 + i * .0138, 9.96) for i in range(8)]
        box = visual_regions._caption_block({"box": lines[0]["box"], "line": lines[0]}, lines)
        self.assertLess(box[3], .27)
        self.assertGreater(box[3], .25)

    def test_formula_leaves_out_body_lines_in_a_narrow_column(self):
        # 正文栏只有页宽的 65%：公式上面紧挨着的正文行不能算进公式
        def line(y, x0, x1, words):
            ws = [{"text": t, "box": [x0, y, x1, y + .011], "fontname": f} for t, f in words]
            return {"box": [x0, y, x1, y + .011], "words": ws, "text": ""}
        body = [line(.55 + i * .0138, .176, .823, [("the", "Times"), ("partition", "Times"), ("Z", "CMMI10")]) for i in range(3)]
        eq = line(.594, .36, .55, [("r", "CMMI10"), ("=", "CMR10")])
        num = line(.594, .80, .823, [("(5)", "Times")])
        lines = sorted(body + [eq, num] + [line(.2 + i * .0138, .176, .823, [("text", "Times")]) for i in range(20)],
                       key=lambda l: (l["box"][1], l["box"][0]))
        (formula,) = visual_regions._formulas(lines)
        self.assertEqual(formula["num"], "5")
        self.assertGreater(formula["box"][1], .58)

    def test_caches_per_page_until_source_changes(self):
        first = visual_regions.page_regions(self.root, self.pdf, 1)
        cache = self.root / "extract" / "page-001.visual.json"
        self.assertTrue(cache.is_file())
        cache.write_text(cache.read_text(encoding="utf-8").replace('"figure"', '"cached"'), encoding="utf-8")
        self.assertTrue(any(r["kind"] == "cached" for r in visual_regions.page_regions(self.root, self.pdf, 1)))
        make_pdf(self.pdf, words=[("plain text only", .1, .1)])
        self.assertEqual(visual_regions.page_regions(self.root, self.pdf, 1), [])
        self.assertTrue(first)


if __name__ == "__main__":
    unittest.main()
