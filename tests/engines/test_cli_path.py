"""设置里填了某个版本目录下的完整路径，客户端升级后那个文件没了：退回 PATH 上的同名命令；填的是普通命令名就照旧。
python -m unittest tests.engines.test_cli_path"""
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from yomiori.engines import codex_desktop, engines


class CliPathTest(unittest.TestCase):
    def test_stale_absolute_path_falls_back_to_path_lookup(self):
        with tempfile.TemporaryDirectory() as tmp:
            gone = str(Path(tmp) / "2.1.330" / "claude.exe")
            lookups = []

            def which(cmd):
                lookups.append(cmd)
                return "/bin/claude" if cmd == "claude" else None

            with mock.patch.object(engines.shutil, "which", which), mock.patch.object(engines.codex_desktop, "path", lambda: None):
                self.assertEqual(engines.claude_path({"command": gone}), "/bin/claude")
                self.assertEqual(lookups, [gone, "claude"])
                self.assertEqual(engines.codex_path({"command": ""}), None)

    def test_existing_or_plain_commands_are_not_replaced(self):
        with tempfile.TemporaryDirectory() as tmp:
            here = Path(tmp) / "claude.exe"
            here.write_bytes(b"")
            with mock.patch.object(engines.shutil, "which", lambda cmd: None):
                self.assertIsNone(engines.claude_path({"command": str(here)}))  # 文件还在但跑不了：不偷换成别的
                self.assertIsNone(engines.claude_path({"command": "my-claude"}))


class CodexDesktopTest(unittest.TestCase):
    """Codex 桌面版每次升级换一个安装目录，PATH 上又没有 codex：从应用登记里找现在的那份。"""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.packages = []
        for patch in (mock.patch.object(codex_desktop, "_packages", lambda: self.packages),
                      mock.patch.object(engines.shutil, "which", lambda cmd: None)):
            patch.start()
            self.addCleanup(patch.stop)

    def install(self, version, files=True):
        name = f"OpenAI.Codex_{version}_x64__2p2nqsd0c76g0"
        exe = self.root / name / "app" / "resources" / "codex.exe"
        if files:
            exe.parent.mkdir(parents=True)
            exe.write_bytes(b"")
        self.packages.append((name, str(self.root / name)))
        return str(exe)

    def test_saved_path_of_an_older_version_moves_to_the_installed_one(self):
        old = self.root / "OpenAI.Codex_26.1120.6357.0_x64__2p2nqsd0c76g0" / "app" / "resources" / "codex.EXE"
        new = self.install("26.1209.5187.0")
        self.assertEqual(engines.codex_path({"command": str(old)}), new)

    def test_upgrade_while_running_is_picked_up_without_a_restart(self):
        first = self.install("26.1120.6357.0")
        self.assertEqual(engines.codex_path({"command": "codex"}), first)
        self.packages.clear()
        self.assertEqual(engines.codex_path({"command": "codex"}), None)
        second = self.install("26.1209.5187.0")
        self.assertEqual(engines.codex_path({"command": "codex"}), second)

    def test_newest_version_with_files_wins(self):
        self.install("26.99.1.0")
        newest = self.install("26.1209.5187.0")  # 按数字比，不按文字比
        self.install("26.1300.1.0", files=False)  # 登记了但文件还没就位
        self.assertEqual(engines.codex_path({}), newest)

    def test_own_command_is_not_replaced(self):
        self.install("26.1209.5187.0")
        here = self.root / "codex.exe"
        here.write_bytes(b"")
        self.assertIsNone(engines.codex_path({"command": "my-codex"}))
        self.assertIsNone(engines.codex_path({"command": str(here)}))  # 文件还在但跑不了：如实报

    def test_not_installed(self):
        self.assertIsNone(engines.codex_path({"command": "codex"}))


class CodexPackagesTest(unittest.TestCase):
    def test_other_systems_do_not_touch_the_registry(self):
        with mock.patch.object(codex_desktop.sys, "platform", "darwin"), mock.patch.dict("sys.modules", {"winreg": None}):
            self.assertEqual(codex_desktop._packages(), [])
            self.assertIsNone(codex_desktop.path())

    def test_runtime_package_is_not_mistaken_for_the_app(self):
        self.assertIsNone(codex_desktop._NAME.match("OpenAI.CodexPrimaryRuntime.v26-1123-915-0_26.1123.915.0_x64__3k8sg7r9htsxt"))


if __name__ == "__main__":
    unittest.main()
