"""Codex 桌面版（Windows 商店包）自带的 codex.exe。

只装桌面版的人 PATH 上没有 codex；安装目录名带版本号，每次升级都换一个，存下来的完整路径会失效。
WindowsApps 不让列目录，所以从当前用户的应用登记里读现在的安装目录；读一次几毫秒，每次现查，升级后不用重启。"""
from __future__ import annotations

import re
import sys
from pathlib import Path

PACKAGES = r"Software\Classes\Local Settings\Software\Microsoft\Windows\CurrentVersion\AppModel\Repository\Packages"
_NAME = re.compile(r"OpenAI\.Codex_(\d+(?:\.\d+)*)_", re.I)  # 不含 OpenAI.CodexPrimaryRuntime…


def _packages() -> list[tuple[str, str]]:
    """[(包全名, 安装目录)]；不是 Windows 或读不到就是空的。"""
    if sys.platform != "win32":
        return []
    import winreg
    out = []
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, PACKAGES) as key:
            for i in range(winreg.QueryInfoKey(key)[0]):
                try:
                    name = winreg.EnumKey(key, i)
                    if _NAME.match(name):
                        with winreg.OpenKey(key, name) as package:
                            out.append((name, str(winreg.QueryValueEx(package, "PackageRootFolder")[0])))
                except OSError:  # 正在升级：这一项刚被删掉
                    continue
    except OSError:
        pass
    return out


def path() -> str | None:
    """现在装着的那份 codex.exe；登记里同时有新旧两版时用新的。"""
    def version(item):
        return tuple(int(n) for n in _NAME.match(item[0])[1].split("."))

    for _, root in sorted(_packages(), key=version, reverse=True):
        exe = Path(root, "app", "resources", "codex.exe")
        if exe.is_file():
            return str(exe)
    return None
