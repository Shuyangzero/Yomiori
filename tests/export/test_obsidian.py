"""写进 Obsidian：再导出只换自动区块，读者写的内容、加的文件头和挪过的位置都保留。"""
import base64
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from yomiori.export import obsidian
from yomiori.library.store import Workspace

PNG = base64.b64encode(b"\x89PNG\r\n\x1a\nfake").decode()


class ObsidianExportTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        # 导出时会 resolve 库路径；临时目录在 Windows 上可能是 8.3 短名（RUNNER~1），macOS 上 /var 是 /private/var 的链接
        base = Path(self.tmp.name).resolve()
        self.vault = base / "vault"
        (self.vault / ".obsidian").mkdir(parents=True)
        paper = base / "lib" / "abc123"
        paper.mkdir(parents=True)
        (paper / "paper.json").write_text(json.dumps({"meta": {"title_en": "Attention Is All You Need", "title_zh": "注意力就是一切",
                                                                "doi": "10.1/xyz", "authors": "A. Author"}, "blocks": []}), encoding="utf-8")
        (paper / "item.json").write_text(json.dumps({"tags": ["大模型"], "labels": ["期刊论文"]}), encoding="utf-8")
        (paper / "figures").mkdir()
        (paper / "figures" / "fig1.png").write_bytes(b"\x89PNGfig")
        self.ws = Workspace(paper)
        self.prefs = base / "prefs.json"
        patcher = mock.patch.object(obsidian.prefs, "path", return_value=self.prefs)
        patcher.start()
        self.addCleanup(patcher.stop)

    def tearDown(self):
        self.tmp.cleanup()

    def export(self, markdown, **extra):
        return obsidian.export_paper(self.ws, {"vault": str(self.vault), "folder": "Papers", "markdown": markdown, **extra})

    def test_reexport_keeps_reader_text_and_frontmatter_and_remembers_vault(self):
        first = self.export("# 注意力就是一切\n\n第一版")
        self.assertTrue(first["created"])
        path = Path(first["path"])
        self.assertEqual(path.parent, self.vault / "Papers")
        text = path.read_text(encoding="utf-8")
        self.assertIn('yomiori_id: "abc123"', text)
        self.assertIn('  - "大模型"', text)
        self.assertIn("第一版", text)
        # 读者在 Obsidian 里加了文件头字段和自己的段落
        text = text.replace("---\n" + obsidian.START, "---\n" + obsidian.START, 1)
        text = text.replace("yomiori_id:", "status: reading\nyomiori_id:", 1) + "我自己的想法\n"
        path.write_text(text, encoding="utf-8")
        second = self.export("# 注意力就是一切\n\n第二版")
        self.assertFalse(second["created"])
        text = path.read_text(encoding="utf-8")
        self.assertIn("第二版", text)
        self.assertNotIn("第一版", text)
        self.assertIn("我自己的想法", text)
        self.assertIn("status: reading", text)
        self.assertEqual(text.count("yomiori_id:"), 1)
        self.assertEqual(obsidian.settings(), {"vault": str(self.vault.resolve()), "folder": "Papers", "is_vault": True})
        self.assertEqual(second["uri"], "obsidian://open?vault=vault&file=Papers%2F%E6%B3%A8%E6%84%8F%E5%8A%9B%E5%B0%B1%E6%98%AF%E4%B8%80%E5%88%87")

    def test_renamed_and_moved_file_is_found_again(self):
        path = Path(self.export("v1")["path"])
        moved = self.vault / "Elsewhere" / "renamed.md"
        moved.parent.mkdir()
        path.rename(moved)
        (self.vault / "Papers" / obsidian.INDEX).unlink()
        result = self.export("v2")
        self.assertEqual(Path(result["path"]), moved.resolve())
        self.assertIn("v2", moved.read_text(encoding="utf-8"))
        self.assertFalse(path.exists())

    def test_broken_markers_are_not_overwritten(self):
        path = Path(self.export("v1")["path"])
        path.write_text(path.read_text(encoding="utf-8").replace(obsidian.END, ""), encoding="utf-8")
        before = path.read_text(encoding="utf-8")
        with self.assertRaises(ValueError):
            self.export("v2")
        self.assertEqual(path.read_text(encoding="utf-8"), before)

    def test_images_become_vault_attachments(self):
        md = f"![粘贴的图](data:image/png;base64,{PNG})\n\n![图 1](/p/abc123/figures/fig1.png)\n\n![外链](https://example.org/a.png)\n\n![越界](/p/abc123/../secret.png)"
        path = Path(self.export(md)["path"])
        text = path.read_text(encoding="utf-8")
        files = sorted(p.name for p in (self.vault / "Papers" / "attachments" / "abc123").iterdir())
        self.assertEqual(len(files), 2)
        for name in files:
            self.assertIn("attachments/abc123/" + name, text)
        self.assertIn("https://example.org/a.png", text)
        self.assertIn("/p/abc123/../secret.png", text)

    def test_bad_inputs_are_refused(self):
        with self.assertRaises(ValueError):
            obsidian.export_paper(self.ws, {"vault": str(self.vault / "missing"), "markdown": "x"})
        with self.assertRaises(ValueError):
            self.export("x", folder="../outside")
        with self.assertRaises(ValueError):
            self.export("   ")
        with self.assertRaises(ValueError):
            obsidian.export_paper(self.ws, {"open": "https://example.org"})


if __name__ == "__main__":
    unittest.main()
