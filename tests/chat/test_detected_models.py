"""本机检测到的 Claude Code / Codex 型号自动进问 AI 的下拉，不重复已存的。"""
import copy
import unittest
from unittest import mock

from yomiori.app import cli_models, config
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


class ChosenModelTest(unittest.TestCase):
    """没装 Claude Code、选了 GPT：提问和页面显示的都得是 GPT，不能悄悄换回名单第一项 Claude。"""
    CATALOG = {"default": "", "models": [{"id": "gpt-5.6-sol", "name": "GPT-5.6-Sol"}]}

    def setUp(self):
        self.installed = {"codex"}
        for patch in (mock.patch.object(engines, "cli_path", side_effect=lambda e, c: e if e in self.installed else None),
                      mock.patch.object(engines, "claude_path", side_effect=lambda c: "claude" if "claude" in self.installed else None),
                      mock.patch.object(engines, "codex_path", side_effect=lambda c: "codex" if "codex" in self.installed else None),
                      mock.patch.object(cli_models, "codex", return_value=self.CATALOG)):
            patch.start()
            self.addCleanup(patch.stop)
        self.cfg = copy.deepcopy(config.DEFAULTS)

    def engine(self, mid=None):
        return chat_models.engine_cfg(self.cfg, mid)[0]["engine"]

    def save(self, default, **options):
        items = chat_models.models(self.cfg)
        next(m for m in items if m["id"] == default).update(options)
        self.cfg["chat"] = {"models": chat_models.sanitize(items, default), "default": default}

    def test_dotted_model_with_effort_still_resolves(self):
        self.save("codex-gpt-5.6-sol", reasoning_effort="high")
        out, _ = chat_models.engine_cfg(self.cfg, None)
        self.assertEqual((out["engine"], out["codex"]["model"], out["codex"]["reasoning_effort"]), ("codex", "gpt-5.6-sol", "high"))

    def test_default_survives_codex_dropping_it_from_the_catalog(self):
        self.save("codex-gpt-5.6-sol")
        with mock.patch.object(cli_models, "codex", return_value={"default": "", "models": []}):
            out, _ = chat_models.engine_cfg(self.cfg, None)
        self.assertEqual((out["engine"], out["codex"]["model"]), ("codex", "gpt-5.6-sol"))

    def test_default_already_lost_by_an_older_version_stays_on_codex(self):
        self.cfg["chat"]["default"] = "codex-gpt-5.5"
        self.assertEqual(self.engine(), "codex")

    def test_factory_default_follows_translation_when_claude_is_missing(self):
        self.cfg["engine"] = "codex"
        self.assertEqual(self.engine(), "codex")
        self.assertEqual(chat_models.find(self.cfg, None)["id"], "gpt")

    def test_claude_stays_default_when_installed(self):
        self.installed.add("claude")
        self.assertEqual(self.engine(), "claude")

    def test_chosen_gpt_is_not_swapped_for_claude_when_codex_goes_missing(self):
        self.installed = {"claude"}
        for default in ("gpt", "codex-gpt-5.6-sol"):
            self.cfg["chat"]["default"] = default
            self.assertEqual(self.engine(), "codex")

    def test_explicitly_asked_model_is_never_swapped(self):
        self.assertEqual(self.engine("opus"), "claude")

    def test_nothing_installed_keeps_the_saved_default(self):
        self.installed.clear()
        self.assertEqual(chat_models.find(self.cfg, None)["id"], "opus")


if __name__ == "__main__":
    unittest.main()
