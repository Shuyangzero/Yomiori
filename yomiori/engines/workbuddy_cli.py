"""WorkBuddy：用 WorkBuddy 桌面版里自带的那份 CodeBuddy CLI，沿用已登录的 WorkBuddy 账号。

WorkBuddy 不往 PATH 里装命令。它的安装目录下 resources/app.asar.unpacked/cli/bin/codebuddy 是一个 Node 脚本，
本机不一定有 Node，所以借 WorkBuddy 自己的 Electron 当 Node 跑（ELECTRON_RUN_AS_NODE=1）。
协议、参数、权限限制和 CodeBuddy CLI 完全一样（codebuddy_cli.py），只是起进程的方式不同。

注意：不能直接对 WorkBuddy 的 exe 跑 --version，那样会弹出 WorkBuddy 窗口；查版本也要带上 ELECTRON_RUN_AS_NODE。

模型：WorkBuddy 不给具体型号，只分四档（`codebuddy --help` 里的 --model）。"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from ..app.i18n import tr
from . import codebuddy_cli

NAME = "WorkBuddy"
MODELS = [("fast-model", "快速"), ("balanced-model", "均衡"), ("primary-model", "主力"), ("deep-model", "深度")]  # i18n-ok 显示时再翻
SCRIPT = Path("resources", "app.asar.unpacked", "cli", "bin", "codebuddy")
NODE_ENV = {"ELECTRON_RUN_AS_NODE": "1"}


def _registry_dirs() -> list[Path]:
    """Windows：从“卸载程序”登记里找 WorkBuddy 的安装目录（装在哪个盘都能找到）。"""
    if sys.platform != "win32":
        return []
    import winreg
    out = []
    roots = [(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Uninstall"),
             (winreg.HKEY_LOCAL_MACHINE, r"Software\Microsoft\Windows\CurrentVersion\Uninstall"),
             (winreg.HKEY_LOCAL_MACHINE, r"Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall")]
    for hive, sub in roots:
        try:
            key = winreg.OpenKey(hive, sub)
        except OSError:
            continue
        with key:
            for i in range(winreg.QueryInfoKey(key)[0]):
                try:
                    with winreg.OpenKey(key, winreg.EnumKey(key, i)) as app:
                        name = str(winreg.QueryValueEx(app, "DisplayName")[0])
                        if not name.lower().startswith("workbuddy"):
                            continue
                        for field in ("InstallLocation", "DisplayIcon"):
                            try:
                                raw = str(winreg.QueryValueEx(app, field)[0]).strip().strip('"')
                            except OSError:
                                continue
                            raw = raw.split(",")[0].strip().strip('"')  # DisplayIcon 是 “…\WorkBuddyAI.exe,0”
                            if raw:
                                p = Path(raw)
                                out.append(p.parent if p.suffix.lower() == ".exe" else p)
                except OSError:
                    continue
    return out


def _candidates(c: dict) -> list[Path]:
    """可能的安装目录或 exe。设置里填了 command（exe、安装目录或那个脚本）就只看它。"""
    given = (c.get("command") or "").strip().strip('"')
    if given:
        return [Path(given).expanduser()]
    if sys.platform == "darwin":
        return [Path(base, "WorkBuddy AI.app") for base in ("/Applications", Path.home() / "Applications")] + \
               [Path(base, "WorkBuddy.app") for base in ("/Applications", Path.home() / "Applications")]
    local = Path(os.environ.get("LOCALAPPDATA", ""))
    return [*_registry_dirs(), local / "Programs" / "WorkBuddyAI", local / "Programs" / "WorkBuddy AI",
            Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "WorkBuddyAI"]


def _resolve(p: Path) -> tuple[Path, Path] | None:
    """一个候选 → (WorkBuddy 的可执行文件, CLI 脚本)。"""
    if p.suffix == ".app":  # macOS：exe 在 Contents/MacOS，脚本在 Contents/Resources
        script = p / "Contents" / "Resources" / "app.asar.unpacked" / "cli" / "bin" / "codebuddy"
        macos = p / "Contents" / "MacOS"
        exes = sorted(macos.iterdir()) if macos.is_dir() else []
        return (exes[0], script) if exes and script.is_file() else None
    if p.is_file() and p.name == "codebuddy":  # 直接给了脚本：…/resources/app.asar.unpacked/cli/bin/codebuddy
        root = p.parents[4]
        exes = sorted(root.glob("WorkBuddy*.exe")) or sorted(root.glob("*.exe"))
        exes = [e for e in exes if not e.name.lower().startswith(("uninstall", "repair"))]
        return (exes[0], p) if exes else None
    root = p.parent if p.is_file() else p
    script = root / SCRIPT
    if not script.is_file():
        return None
    exe = p if p.is_file() else next((e for e in sorted(root.glob("WorkBuddy*.exe"))), None)
    return (exe, script) if exe else None


def locate(c: dict) -> tuple[Path, Path] | None:
    for cand in _candidates(c):
        try:
            found = _resolve(cand)
        except OSError:
            found = None
        if found:
            return found
    return None


def path(c: dict) -> str | None:
    found = locate(c)
    return str(found[0]) if found else None


def launch(c: dict) -> list[str]:
    found = locate(c)
    if not found:
        from .engines import EngineError
        raise EngineError(tr("找不到 WorkBuddy。请先安装 WorkBuddy 桌面版并登录；装在别处的话，在设置里填它的安装位置"))
    return [str(found[0]), str(found[1])]


def version(c: dict) -> str:
    """WorkBuddy 自带的 CLI 版本。必须带 ELECTRON_RUN_AS_NODE，否则会打开 WorkBuddy 窗口。"""
    from . import engines
    try:
        return "CodeBuddy " + subprocess.run(
            [*launch(c), "--version"], capture_output=True, text=True, timeout=30, env={**os.environ, **NODE_ENV},
            creationflags=engines._NO_WINDOW).stdout.strip().splitlines()[0]
    except Exception:  # noqa: BLE001
        return ""


def run(c: dict, prompt: str, cwd: Path, images: list[Path], cancel=None, meter=None) -> str:
    return codebuddy_cli.run(c, prompt, cwd, images, cancel, meter, launch=launch(c), extra_env=NODE_ENV, name=NAME)
