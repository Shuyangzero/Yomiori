"""本机检测到的 Claude Code / Codex 型号自动进问 AI 的下拉，不重复已存的。"""
import unittest
from unittest import mock

from yomiori.app import cli_models
from yomiori.chat import chat_models
from yomiori.engines import engines


class DetectedModelsTest(unittest.TestCase):
    def merged(self, stored):
        catalog = {"models": [{"id": "gpt-6-astra", "name": "GPT-6-Astra"}, {"id": "gpt-6-sol", "name": "GPT-6-Sol"}]}
        with mock.patch.object(engines, "claude_path", return_value="claude"), \
                mock.patch.object(engines, "codex_path", return_value="codex"), \
                mock.patch.object(cli_models, "codex", return_value=catalog):
            return chat_models._with_detected({}, stored)

    def test_adds_claude_aliases_and_codex_catalog(self):
        out = self.merged([])
        self.assertIn(("claude", "opus"), {(m["engine"], m["model"]) for m in out})
        self.assertIn(("codex", "gpt-6-sol"), {(m["engine"], m["model"]) for m in out})
        self.assertTrue(all(m["auto"] for m in out))

    def test_saved_model_with_effort_is_not_listed_twice(self):
        saved = {"id": "codex-gpt-6-astra", "name": "GPT-6-Astra", "engine": "codex",
                 "model": "gpt-6-astra", "reasoning_effort": "high"}
        out = self.merged([saved])
        self.assertEqual(sum(m["model"] == "gpt-6-astra" for m in out), 1)
        self.assertEqual(len({m["id"] for m in out}), len(out))


if __name__ == "__main__":
    unittest.main()
