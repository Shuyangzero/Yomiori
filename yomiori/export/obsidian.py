"""把一篇论文的笔记写进 Obsidian 库，可以反复导出。

做法借自 PaperRead 的 Obsidian 导出（MIT，YuriyLin、LiangXiLin）：
- 程序生成的内容放在 <!-- yomiori:managed:start --> 和 <!-- yomiori:managed:end --> 之间，
  再导出只换这一段；读者在 Obsidian 里写在标记外面的内容原样保留；
- 文件头（frontmatter）记 yomiori_id，库里有一份索引记着每篇写到了哪个文件。读者改了文件名、
  挪了位置，下次也能找回同一个文件，不会另起一份；
- 笔记里的图片（粘贴进论文笔记的、问 AI 附的、裁下来的图表）落成库里的附件，链接改成相对路径。

笔记正文由阅读页按导出选项生成（和“下载 Markdown”同一份），这里负责落盘。
"""
from __future__ import annotations

import base64
import binascii
import hashlib
import json
import os
import re
from pathlib import Path, PurePosixPath
from urllib.parse import unquote

from ..app import prefs
from ..app.i18n import tr
from ..library.store import Workspace, now_iso, read_json, write_json_atomic

START = "<!-- yomiori:managed:start -->"
END = "<!-- yomiori:managed:end -->"
INDEX = ".yomiori-index.json"
DEFAULT_FOLDER = "Yomiori"
MAX_MARKDOWN = 8_000_000
MAX_SCAN = 3000
_UNSAFE = re.compile(r'[\\/:*?"<>|#^\[\]\x00-\x1f]')
_IMAGE = re.compile(r"(!\[[^\]]*\]\()(\s*<?)([^\s)>]+)(>?\s*\))")
_LOCAL_DIRS = ("chat-media", "figures", "pages", "media")
_EXT = {"image/png": ".png", "image/jpeg": ".jpg", "image/gif": ".gif", "image/webp": ".webp", "image/svg+xml": ".svg"}


def settings() -> dict:
    lib = prefs.load().get("library") or {}
    vault = str(lib.get("obsidian_vault") or "")
    folder = str(lib.get("obsidian_folder") or DEFAULT_FOLDER)
    return {"vault": vault, "folder": folder, "is_vault": bool(vault) and (Path(vault) / ".obsidian").is_dir()}


def _safe_name(value: str, fallback: str) -> str:
    name = _UNSAFE.sub(" ", value or "")
    name = re.sub(r"\s+", " ", name).strip().strip(".")
    return (name or fallback)[:90].rstrip()


def _safe_folder(value: str) -> PurePosixPath:
    parts = [p for p in re.split(r"[\\/]+", value or "") if p.strip()]
    clean = [_safe_name(p, "") for p in parts]
    if not parts or any(not p or p in (".", "..") or p.startswith(".") for p in clean):
        raise ValueError(tr("库里的文件夹名不对"))
    return PurePosixPath(*clean)


def _yaml(value) -> str:
    return json.dumps(str(value), ensure_ascii=False)


def _frontmatter(ws: Workspace, title: str) -> dict:
    meta = ws.load("paper").get("meta", {}) or {}
    item = ws.load("item") or {}
    doi = str(meta.get("doi") or "").removeprefix("https://doi.org/")
    url = meta.get("url") or (f"https://doi.org/{doi}" if doi else "")
    tags = ["yomiori"] + [t for t in (item.get("tags") or []) if isinstance(t, str)] + [t for t in (item.get("labels") or []) if isinstance(t, str)]
    tags = list(dict.fromkeys(re.sub(r"[\s#,]+", "-", t.strip()).strip("-") for t in tags if t.strip()))
    out = {"title": title, "title_en": meta.get("title_en") or "", "authors": meta.get("authors") or "",
           "date": meta.get("date") or meta.get("year") or "", "doi": doi, "url": url,
           "yomiori_id": ws.id, "yomiori_link": f"yomiori://open?id={ws.id}", "exported": now_iso()}
    out = {k: v for k, v in out.items() if v}
    out["tags"] = tags
    return out


def _render_frontmatter(fields: dict, keep: list[str]) -> str:
    lines = ["---"]
    for key, value in fields.items():
        if key == "tags":
            lines.append("tags:")
            lines += [f"  - {_yaml(t)}" for t in value]
        else:
            lines.append(f"{key}: {_yaml(value)}")
    lines += keep
    lines.append("---")
    return "\n".join(lines)


def _split_frontmatter(text: str) -> tuple[list[str], str]:
    """(读者自己加在文件头里的行, 文件头后面的正文)。我们写的键每次重写，别的键原样保留。"""
    if not text.startswith("---"):
        return [], text
    end = re.search(r"^---\s*$", text[3:], re.M)
    if not end:
        return [], text
    head = text[3:3 + end.start()].strip("\n").splitlines()
    body = text[3 + end.end():].lstrip("\n")
    ours = {"title", "title_en", "authors", "date", "doi", "url", "yomiori_id", "yomiori_link", "exported", "tags"}
    keep, skipping = [], False
    for line in head:
        key = re.match(r"^([A-Za-z0-9_\-]+)\s*:", line)
        if key:
            skipping = key.group(1) in ours
        elif not line.startswith((" ", "\t", "-")):
            skipping = False
        if not skipping:
            keep.append(line)
    return keep, body


def _file_id(path: Path) -> str:
    try:
        with path.open(encoding="utf-8", errors="replace") as f:
            head = f.read(4000)
    except OSError:
        return ""
    m = re.search(r"^yomiori_id:\s*\"?([A-Za-z0-9_\-]+)\"?\s*$", head, re.M) if head.startswith("---") else None
    return m.group(1) if m else ""


def _find_existing(vault: Path, folder: Path, pid: str, index: dict) -> Path | None:
    rel = (index.get("papers") or {}).get(pid)
    if isinstance(rel, str):
        path = (vault / rel).resolve()
        if path.is_relative_to(vault) and path.is_file() and _file_id(path) == pid:
            return path
    scanned = 0
    for path in vault.rglob("*.md"):  # 读者把文件挪去了别处：按文件头里的 yomiori_id 找
        if any(part.startswith(".") for part in path.relative_to(vault).parts):
            continue
        scanned += 1
        if scanned > MAX_SCAN:
            break
        if _file_id(path) == pid:
            return path
    return None


def _attachments(ws: Workspace, markdown: str, vault: Path, note_path: Path, folder: Path) -> str:
    """把图片落到 <文件夹>/attachments/<论文>/ 下，链接改成相对这份笔记的路径。"""
    target = folder / "attachments" / ws.id
    written: dict[str, str] = {}

    def place(data: bytes, ext: str) -> str:
        name = hashlib.sha256(data).hexdigest()[:16] + ext
        if name not in written:
            target.mkdir(parents=True, exist_ok=True)
            path = target / name
            if not path.exists():
                path.write_bytes(data)
            written[name] = os.path.relpath(path, note_path.parent).replace(os.sep, "/")
        return written[name]

    def one(m: re.Match) -> str:
        src = m.group(3)
        try:
            if src.startswith("data:"):
                head, _, payload = src.partition(",")
                mime = head[5:].split(";")[0].lower()
                if mime not in _EXT or ";base64" not in head:
                    return m.group(0)
                data = base64.b64decode(payload, validate=False)
                if len(data) > 20_000_000:
                    return m.group(0)
                return m.group(1) + m.group(2) + place(data, _EXT[mime]) + m.group(4)
            rel = re.sub(r"^https?://[^/]+", "", unquote(src)).removeprefix(f"/p/{ws.id}/")
            path = PurePosixPath(rel.split("?")[0].split("#")[0])
            if path.is_absolute() or ".." in path.parts or not path.parts or path.parts[0] not in _LOCAL_DIRS:
                return m.group(0)
            source = (ws.root / path).resolve()
            if not source.is_relative_to(ws.root.resolve()) or not source.is_file() or source.suffix.lower() not in (".png", ".jpg", ".jpeg", ".webp", ".gif", ".svg"):
                return m.group(0)
            return m.group(1) + m.group(2) + place(source.read_bytes(), source.suffix.lower()) + m.group(4)
        except (OSError, ValueError, binascii.Error):
            return m.group(0)

    return _IMAGE.sub(one, markdown)


def export_paper(ws: Workspace, body: dict) -> dict:
    """body：vault（库的路径）、folder（库里的文件夹）、markdown（阅读页按选项生成的笔记）、title。
    check=true 时只返回记住的库和文件夹。"""
    if body.get("check"):
        return settings()
    if body.get("open"):  # 桌面版里网页不能直接拉起 obsidian:// 链接，由本地服务交给系统
        uri = str(body["open"])
        if not re.fullmatch(r"obsidian://open\?vault=[^&\s]+&file=[^&\s]+", uri):
            raise ValueError(tr("链接不对"))
        import webbrowser
        webbrowser.open(uri)
        return {"ok": True}
    vault_raw = str(body.get("vault") or "").strip()
    if not vault_raw:
        raise ValueError(tr("先选一个 Obsidian 库"))
    vault = Path(vault_raw).expanduser()
    if not vault.is_absolute() or not vault.is_dir():
        raise ValueError(tr("找不到这个文件夹：{path}", path=vault_raw))
    vault = vault.resolve()
    folder_rel = _safe_folder(str(body.get("folder") or DEFAULT_FOLDER))
    markdown = body.get("markdown")
    if not isinstance(markdown, str) or not markdown.strip():
        raise ValueError(tr("没有可导出的笔记"))
    if len(markdown) > MAX_MARKDOWN:
        raise ValueError(tr("笔记太大了，去掉一些图片再导出"))
    meta = ws.load("paper").get("meta", {}) or {}
    title = str(body.get("title") or meta.get("short_zh") or meta.get("title_zh") or meta.get("title_en") or ws.id)
    folder = vault / folder_rel
    folder.mkdir(parents=True, exist_ok=True)
    index_path = folder / INDEX
    index = read_json(index_path, {}) or {}

    path = _find_existing(vault, folder, ws.id, index)
    created = path is None
    if created:
        base = _safe_name(title, ws.id)
        path = folder / (base + ".md")
        k = 2
        while path.exists():
            path = folder / f"{base} ({k}).md"
            k += 1
    managed = START + "\n" + _attachments(ws, markdown.strip(), vault, path, folder) + "\n" + END
    fields = _frontmatter(ws, title)
    if created:
        text = (_render_frontmatter(fields, []) + "\n" + managed + "\n\n## " + tr("我的想法") + "\n\n")
    else:
        old = path.read_text(encoding="utf-8", errors="replace")
        keep, rest = _split_frontmatter(old)
        if rest.count(START) != 1 or rest.count(END) != 1 or rest.index(START) > rest.index(END):
            raise ValueError(tr("{name} 里的自动区块标记被改动了，为了不覆盖你写的内容，这次没有导出。把两行标记恢复或删掉这份文件后再导出",
                                name=path.name))
        before, after = rest.split(START, 1)[0], rest.split(END, 1)[1]
        text = _render_frontmatter(fields, keep) + "\n" + before + managed + after
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8", newline="\n")
    os.replace(tmp, path)

    rel = path.relative_to(vault).as_posix()
    index.setdefault("papers", {})[ws.id] = rel
    index["updated"] = now_iso()
    write_json_atomic(index_path, index)
    prefs.save({"library": {"obsidian_vault": str(vault), "obsidian_folder": folder_rel.as_posix()}})
    return {"path": str(path), "relative": rel, "created": created, "vault": str(vault), "folder": folder_rel.as_posix(),
            "is_vault": (vault / ".obsidian").is_dir(),
            "uri": "obsidian://open?vault=" + _uri(vault.name) + "&file=" + _uri(rel.removesuffix(".md"))}


def _uri(value: str) -> str:
    from urllib.parse import quote
    return quote(value, safe="")
