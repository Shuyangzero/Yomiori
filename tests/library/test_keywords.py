"""论文自己印的关键词：从抽出来的首页文字里认，以及导入后自动补关键词。  python -m unittest tests.library.test_keywords"""
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from yomiori.library import keywords
from yomiori.library.store import Workspace


class FromTextTest(unittest.TestCase):
    def test_inline_list(self):
        self.assertEqual(keywords.from_text("Title\nKeywords: stock prediction; graph neural network; LLM\nAbstract text"),
                         ["stock prediction", "graph neural network", "LLM"])

    def test_one_per_line_with_blank_lines_and_spaced_abstract(self):
        text = "a r t i c l e i n f o\n\nKeywords:\n\nMarket sentiment analysis\n\nIntra-stock mamba\n\nStock trend prediction\n\na b s t r a c t\n\nStock trend prediction faces"
        self.assertEqual(keywords.from_text(text), ["Market sentiment analysis", "Intra-stock mamba", "Stock trend prediction"])

    def test_wrapped_list_joins_the_broken_phrase(self):
        text = "KEYWORDS\n\nGraph neural networks, graph structure learning, multivariate time\n\nseries forecasting, State Space\n\nModels\n\n∗Corresponding Author."
        self.assertEqual(keywords.from_text(text), ["Graph neural networks", "graph structure learning",
                                                    "multivariate time series forecasting", "State Space Models"])

    def test_stops_before_section_heading_and_footnotes(self):
        text = "Index Terms—Stock prediction, Data mining, Future fusion\nI. INTRODUCTION\nThe stock market is a financial platform"
        self.assertEqual(keywords.from_text(text), ["Stock prediction", "Data mining", "Future fusion"])
        text = "关键词 大语言模型; 实证资产定价; 经济金融文本分析\n收稿日期: 2025-08-20\n基金项目: 国家自然科学基金"
        self.assertEqual(keywords.from_text(text), ["大语言模型", "实证资产定价", "经济金融文本分析"])

    def test_pdf_hyphenation(self):
        text = "Keywords\nQuantitative Fi\x02nance, Time\x02series Forecasting, stock investment simula-tion, auto-encoder"
        self.assertEqual(keywords.from_text(text), ["Quantitative Finance", "Time-series Forecasting", "stock investment simulation", "auto-encoder"])

    def test_chinese_space_separated(self):
        self.assertEqual(keywords.from_text("关键词：分析师 文本语调 股价同步性\n"), ["分析师", "文本语调", "股价同步性"])

    def test_false_matches_give_nothing(self):
        self.assertEqual(keywords.from_text("关键词识别、词汇关联、统计方法和概念级技术。"), [])
        self.assertEqual(keywords.from_text("Keywords are extracted from every report and then ranked by how often they appear"), [])
        self.assertEqual(keywords.from_text("Index Terms—Article submission, IEEE, IEEEtran, journal, LaTeX"), [])
        self.assertEqual(keywords.from_text("no heading here"), [])


class AfterImportTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp()) / "aaaaaaaaaaaa"
        (self.root / "extract").mkdir(parents=True)
        (self.root / "item.json").write_text(json.dumps({"tags": []}), "utf-8")
        self.ws = Workspace(self.root)
        self.cfg = {"engine": "codex"}

    def _page(self, text):
        (self.root / "extract" / "page-001.txt").write_text(text, "utf-8")

    def test_author_keywords_saved_without_model(self):
        from yomiori.chat import paper_keywords
        self._page("Keywords: supply chain; customer momentum\nAbstract")
        with mock.patch.object(paper_keywords, "generate") as gen:
            self.assertIsNone(paper_keywords.after_import(None, self.ws, self.cfg))
        gen.assert_not_called()
        self.assertEqual(self.ws.load("item")["keywords"], ["supply chain", "customer momentum"])

    def test_model_only_when_switched_on(self):
        from yomiori.chat import paper_keywords
        self._page("No keyword line on this page")
        with mock.patch.object(paper_keywords, "enabled", return_value=False), mock.patch.object(paper_keywords, "generate") as gen:
            self.assertIsNone(paper_keywords.after_import(None, self.ws, self.cfg))
        gen.assert_not_called()
        with mock.patch.object(paper_keywords, "enabled", return_value=True), \
                mock.patch.object(paper_keywords, "generate", return_value=["因子挖掘", "大语言模型"]):
            paper_keywords.after_import(None, self.ws, self.cfg).join(5)
        self.assertEqual(self.ws.load("item")["keywords"], ["因子挖掘", "大语言模型"])

    def test_existing_keywords_and_ai_opt_out_are_left_alone(self):
        from yomiori.chat import paper_keywords
        self._page("Keywords: a b; c d")
        self.ws.patch_item({"keywords": ["mine"]})
        self.assertIsNone(paper_keywords.after_import(None, self.ws, self.cfg))
        self.assertEqual(self.ws.load("item")["keywords"], ["mine"])
        self.ws.update("item", lambda item: item.update(keywords=[], ai_indexed=False))
        self._page("nothing")
        with mock.patch.object(paper_keywords, "enabled", return_value=True), mock.patch.object(paper_keywords, "generate") as gen:
            self.assertIsNone(paper_keywords.after_import(None, self.ws, self.cfg))
        gen.assert_not_called()


if __name__ == "__main__":
    unittest.main()
