"""文献库列表只重读改动过的论文，结果始终和逐篇重读一样。
python -m unittest tests.library.test_list_cache"""
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from yomiori.library.library import Library


class ListCacheTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.lib = Library(Path(tmp.name))
        for pid in ("paper0001", "paper0002"):
            self.write(pid, "paper", {"meta": {"title_en": pid}})

    def write(self, pid, name, data):
        folder = self.lib.root / pid
        folder.mkdir(exist_ok=True)
        (folder / f"{name}.json").write_text(json.dumps(data), encoding="utf-8")

    def listed(self):
        """返回 (列表, 这次重读了哪些论文)，并核对和逐篇重读的结果一致。"""
        read, original = [], self.lib.summary
        with mock.patch.object(self.lib, "summary", lambda ws: (read.append(ws.id), original(ws))[1]):
            out = self.lib.list()
        self.assertEqual(out, [original(ws) for ws in self.lib.all()])
        return out, read

    def test_unchanged_papers_are_not_read_again(self):
        self.assertEqual(self.listed()[1], ["paper0001", "paper0002"])
        self.assertEqual(self.listed()[1], [])

    def test_every_source_file_of_the_summary_triggers_a_reread(self):
        self.listed()
        for name, data in (("item", {"starred": True}), ("job", {"state": "running", "done": 1}),
                           ("reader", {"progress": {"ratio": 0.5}}), ("discussion", {"entries": [{"id": "e1"}]}),
                           ("paper", {"meta": {"title_en": "A longer new title"}})):
            with self.subTest(name=name):
                self.write("paper0002", name, data)
                self.assertEqual(self.listed()[1], ["paper0002"])

    def test_changes_made_through_the_app_show_up(self):
        self.listed()
        self.lib.ws("paper0001").patch_item({"status": "reading"})
        self.assertEqual(self.listed()[0][0]["status"], "reading")

    def test_cover_appears_when_it_is_rendered_later(self):
        self.assertEqual(self.listed()[0][0]["thumb"], "")
        pages = self.lib.root / "paper0001" / "pages"
        pages.mkdir()
        (pages / "page-001.webp").write_bytes(b"")
        self.assertEqual(self.listed()[0][0]["thumb"], "/p/paper0001/pages/page-001.webp")

    def test_authors_saved_as_a_list_are_listed_as_text(self):
        self.write("paper0001", "item", {"meta_override": {"authors": ["Ada Chen", "Bo Lin"]}})
        self.assertEqual([i["authors"] for i in self.listed()[0]], ["Ada Chen, Bo Lin", ""])

    def test_added_and_removed_papers(self):
        self.listed()
        shutil.rmtree(self.lib.root / "paper0001")
        self.write("paper0003", "paper", {"meta": {}})
        self.assertEqual([i["id"] for i in self.listed()[0]], ["paper0002", "paper0003"])

    def test_damaged_file_is_reported_and_recovers(self):
        self.listed()
        path = self.lib.root / "paper0001" / "reader.json"
        path.write_text("{broken", encoding="utf-8")
        for _ in range(2):
            self.assertIn("load_error", self.lib.list()[0])
        path.write_text("{}", encoding="utf-8")
        self.assertNotIn("load_error", self.listed()[0][0])

    def test_callers_cannot_change_the_cached_summary(self):
        self.listed()
        self.lib.list()[0]["title_en"] = "changed by a caller"
        self.assertEqual(self.listed()[0][0]["title_en"], "paper0001")


if __name__ == "__main__":
    unittest.main()
