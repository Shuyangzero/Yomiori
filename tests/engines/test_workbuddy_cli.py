"""WorkBuddy：找到桌面版自带的 CodeBuddy CLI，借它的 Electron 当 Node 跑；问 AI 名单自动列出四档。"""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from yomiori.app import config
from yomiori.chat import chat_models
from yomiori.engines import codebuddy_cli, engines, workbuddy_cli


class WorkBuddyCliTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "WorkBuddyAI"
        script = self.root / workbuddy_cli.SCRIPT
        script.parent.mkdir(parents=True)
        script.write_text("#!/usr/bin/env node\n")
        self.exe = self.root / "WorkBuddyAI.exe"
        self.exe.write_bytes(b"MZ")
        (self.root / "Uninstall WorkBuddyAI.exe").write_bytes(b"MZ")
        self.script = script
        self.cfg = config.DEFAULTS["workbuddy"] | {"command": str(self.root)}

    def test_locate_from_install_dir_exe_or_script(self):
        for given in (self.root, self.exe, self.script):
            with self.subTest(given=given.name):
                self.assertEqual(workbuddy_cli.locate({"command": str(given)}), (self.exe, self.script))
        self.assertIsNone(workbuddy_cli.locate({"command": str(self.root.parent / "nowhere")}))
        self.assertEqual(engines.cli_path("workbuddy", self.cfg), str(self.exe))

    def test_registry_install_found_without_settings(self):
        with mock.patch.object(workbuddy_cli, "_registry_dirs", return_value=[self.root]), \
                mock.patch.object(workbuddy_cli.sys, "platform", "win32"):
            self.assertEqual(workbuddy_cli.locate({"command": ""}), (self.exe, self.script))

    def test_run_goes_through_electron_as_node_with_codebuddy_safety_args(self):
        calls = []

        def popen(args, **kwargs):
            calls.append({"args": args, **kwargs})
            return mock.Mock(returncode=0)

        out = json.dumps({"type": "result", "subtype": "success", "result": "answer"})
        with mock.patch.object(codebuddy_cli.subprocess, "Popen", side_effect=popen), \
                mock.patch.object(engines, "_communicate", return_value=out), \
                mock.patch.object(codebuddy_cli.netcheck, "proxy_env", return_value=None), \
                mock.patch.dict(os.environ, {}, clear=True):
            text = engines._run({"engine": "workbuddy", "workbuddy": self.cfg | {"model": "balanced-model"}}, "q", self.root, None, None, None)
        self.assertEqual(text, "answer")
        args, env = calls[0]["args"], calls[0]["env"]
        self.assertEqual(args[:2], [str(self.exe), str(self.script)])
        self.assertEqual(args[args.index("--model") + 1], "balanced-model")
        self.assertIn("--strict-mcp-config", args)
        self.assertEqual(env["ELECTRON_RUN_AS_NODE"], "1")
        self.assertNotIn("ELECTRON_RUN_AS_NODE", os.environ)  # 只给子进程，不污染服务自己的环境
        self.assertEqual(engines.image_mode({"engine": "workbuddy"}), "attached")

    def test_missing_install_and_errors_say_workbuddy(self):
        with self.assertRaisesRegex(engines.EngineError, "WorkBuddy"):
            workbuddy_cli.run({"command": str(self.root.parent / "nowhere")}, "q", self.root, [])
        with mock.patch.object(codebuddy_cli.subprocess, "Popen", return_value=mock.Mock(returncode=1)), \
                mock.patch.object(engines, "_communicate", return_value='{"type":"result","is_error":true,"result":"请先登录"}'), \
                mock.patch.object(codebuddy_cli.netcheck, "proxy_env", return_value=None):
            with self.assertRaisesRegex(engines.EngineError, "WorkBuddy.*请先登录"):
                workbuddy_cli.run(self.cfg, "q", self.root, [])

    def test_version_never_launches_the_desktop_window(self):
        seen = {}

        def fake(args, **kwargs):
            seen.update(args=args, env=kwargs["env"])
            return mock.Mock(stdout="2.137.1\n")

        with mock.patch.object(workbuddy_cli.subprocess, "run", side_effect=fake):
            self.assertEqual(engines.cli_version("workbuddy", self.cfg, str(self.exe)), "CodeBuddy 2.137.1")
        self.assertEqual(seen["args"], [str(self.exe), str(self.script), "--version"])
        self.assertEqual(seen["env"]["ELECTRON_RUN_AS_NODE"], "1")

    def test_ask_ai_list_shows_four_tiers_when_installed(self):
        cfg = config.DEFAULTS | {"workbuddy": self.cfg, "chat": {"models": []}}
        with mock.patch.object(engines, "claude_path", return_value=None), mock.patch.object(engines, "codex_path", return_value=None):
            got = [(m["engine"], m["model"], m["name"]) for m in chat_models.models(cfg) if m["engine"] == "workbuddy"]
            self.assertEqual([g[1] for g in got], ["fast-model", "balanced-model", "primary-model", "deep-model"])
            self.assertTrue(all(name.startswith("WorkBuddy · ") for _, _, name in got))
            ecfg, _ = chat_models.engine_cfg(cfg, "workbuddy-deep")
            self.assertEqual((ecfg["engine"], ecfg["workbuddy"]["model"]), ("workbuddy", "deep-model"))
            gone = config.DEFAULTS | {"workbuddy": {"command": str(self.root.parent / "nowhere")}, "chat": {"models": []}}
            self.assertFalse(any(m["engine"] == "workbuddy" for m in chat_models.models(gone)))

    def test_deepseek_appears_once_its_key_is_saved(self):
        base = config.DEFAULTS | {"workbuddy": {"command": str(self.root.parent / "nowhere")}, "chat": {"models": []}}
        with mock.patch.object(engines, "claude_path", return_value=None), mock.patch.object(engines, "codex_path", return_value=None):
            self.assertFalse(any(m.get("preset") == "deepseek" for m in chat_models.models(base)))
            keyed = base | {"openai": base["openai"] | {"keys": {"deepseek": "sk-test"}}}
            ds = [m for m in chat_models.models(keyed) if m.get("preset") == "deepseek"]
            self.assertEqual([m["model"] for m in ds], ["deepseek-flash", "deepseek-v4-pro"])
            ecfg, _ = chat_models.engine_cfg(keyed, ds[0]["id"])
            self.assertEqual((ecfg["engine"], ecfg["openai"]["base_url"], ecfg["openai"]["api_key"]),
                             ("openai", "https://api.deepseek.com", "sk-test"))


if __name__ == "__main__":
    unittest.main()
