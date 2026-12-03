import json
import tempfile
import unittest
from pathlib import Path

from yomiori.library.store import Workspace


class LabelsTest(unittest.TestCase):
    """标签（labels）和分类（tags）分开存：平的短词，去重、去首尾空格，格式不对就拒绝。"""

    def setUp(self):
        self.root = Path(tempfile.mkdtemp()) / "aaaaaaaaaaaa"
        self.root.mkdir()
        (self.root / "item.json").write_text(json.dumps({"tags": ["文本分析/研报"], "status": "unread"}), "utf-8")
        self.ws = Workspace(self.root)

    def test_labels_saved_apart_from_tags(self):
        item = self.ws.patch_item({"labels": ["期刊论文", " 待补全文 ", "期刊论文"]})
        self.assertEqual(item["labels"], ["期刊论文", "待补全文"])
        self.assertEqual(item["tags"], ["文本分析/研报"])

    def test_bad_labels_rejected_without_writing(self):
        for bad in ("期刊论文", [""], ["  "], ["x" * 41], [1], ["a"] * 51):
            with self.assertRaises(ValueError):
                self.ws.patch_item({"labels": bad})
        self.assertNotIn("labels", self.ws.load("item"))


if __name__ == "__main__":
    unittest.main()
