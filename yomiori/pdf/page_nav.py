"""Ways to move around a paper read directly as PDF: its bookmarks, the links on its pages and where its
figures and tables are.

The outline fills 目录, links become clickable boxes over the page images (a citation jumps to the reference
list, a URL opens), and the figure/table index lets [图 2](#fig:2) in AI answers jump to that page. Positions are
fractions of the page measured from its top-left corner, like the text layer. Read once per source PDF and cached
in extract/pdf-nav.json.
"""
from __future__ import annotations

import ctypes
import json
import re
from pathlib import Path

from ..library.store import write_json_atomic
from .links import safe_url

_VERSION = 1
MAX_OUTLINE = 600
MAX_LINKS = 400  # per page
# A caption starts its line and goes on with punctuation or a capital: "Figure 2:", "Table A.1 –",
# "Figure 2 Cumulative Returns". A sentence that starts with a mention ("Table 3 reports …") does not.
_CAPTION = re.compile(r"^[ \t]*(Figure|Fig\.|FIGURE|Table|TABLE)[ \t]+((?:[A-Z]\.?)?\d+(?:\.\d+)*)(?:[ \t]*[.:|–—]|[ \t]+-|[ \t]+(?=[A-Z(\"“]))", re.M)
_SECTION = re.compile(r"^\s*((?:\d+|[A-Z])(?:\.\d+)*)\.?\s+\S")


def _top(box: tuple[float, float, float, float], mode: int, view: list[float]) -> float:
    """Where a destination puts the top of the window, as a fraction of the page; 0 when it does not say."""
    from pypdfium2 import raw
    left, top, width, height = box
    y = None
    if mode == raw.PDFDEST_VIEW_XYZ and len(view) >= 2:
        y = view[1]
    elif mode in (raw.PDFDEST_VIEW_FITH, raw.PDFDEST_VIEW_FITBH) and view:
        y = view[0]
    elif mode == raw.PDFDEST_VIEW_FITR and len(view) >= 4:
        y = view[3]
    if not y or not height:
        return 0.0
    return round(min(1.0, max(0.0, (top - y) / height)), 4)


def _view(dest) -> tuple[int, list[float]]:
    from pypdfium2 import raw
    count = ctypes.c_ulong()
    params = (raw.FS_FLOAT * 4)()
    mode = raw.FPDFDest_GetView(dest, ctypes.byref(count), params)
    return mode, [float(params[i]) for i in range(min(4, count.value))]


def extract(pdf: Path) -> dict:
    from contextlib import closing
    from pypdfium2 import raw
    from .pdfwork import open_pdf

    with open_pdf(pdf) as doc:
        boxes = []  # (left, top, width, height) of what is rendered, None for rotated pages
        for i in range(len(doc)):
            with closing(doc[i]) as page:
                left, bottom, right, top = page.get_cropbox()
                boxes.append((left, top, right - left, top - bottom) if page.get_rotation() == 0 else None)

        def place(dest) -> tuple[int, float] | None:
            index = raw.FPDFDest_GetDestPageIndex(doc.raw, dest)
            if not 0 <= index < len(boxes):
                return None
            mode, view = _view(dest)
            return index + 1, (_top(boxes[index], mode, view) if boxes[index] else 0.0)

        outline = []
        for mark in doc.get_toc(max_depth=8):
            dest = mark.get_dest()
            title = " ".join((mark.get_title() or "").split())[:200]
            where = place(dest.raw) if dest is not None and title else None
            if where:
                outline.append({"title": title, "level": mark.level, "page": where[0], "top": where[1]})
                if len(outline) >= MAX_OUTLINE:
                    break

        links: dict[str, list[dict]] = {}
        for i, box in enumerate(boxes):
            if not box:
                continue
            left, top, width, height = box
            found = []
            with closing(doc[i]) as page:
                start, link = ctypes.c_int(0), raw.FPDF_LINK()
                while len(found) < MAX_LINKS and raw.FPDFLink_Enumerate(page.raw, ctypes.byref(start), ctypes.byref(link)):
                    rect = raw.FS_RECTF()
                    if not raw.FPDFLink_GetAnnotRect(link, ctypes.byref(rect)):
                        continue
                    x0, x1 = sorted((rect.left, rect.right))
                    y0, y1 = sorted((rect.bottom, rect.top))
                    frac = [round((x0 - left) / width, 4), round((top - y1) / height, 4),
                            round((x1 - x0) / width, 4), round((y1 - y0) / height, 4)]
                    if frac[2] <= 0.002 or frac[3] <= 0.002 or not (-0.05 <= frac[0] <= 1 and -0.05 <= frac[1] <= 1):
                        continue
                    item: dict = {"rect": frac}
                    dest = raw.FPDFLink_GetDest(doc.raw, link)
                    action = raw.FPDFLink_GetAction(link)
                    if not dest and action:
                        kind = raw.FPDFAction_GetType(action)
                        if kind == raw.PDFACTION_URI:
                            size = raw.FPDFAction_GetURIPath(doc.raw, action, None, 0)
                            buf = ctypes.create_string_buffer(size)
                            raw.FPDFAction_GetURIPath(doc.raw, action, buf, size)
                            url = safe_url(buf.value.decode("utf-8", "replace").strip())
                            if url:
                                item["url"] = url
                        elif kind == raw.PDFACTION_GOTO:
                            dest = raw.FPDFAction_GetDest(doc.raw, action)
                    if dest and "url" not in item:
                        where = place(dest)
                        if where:
                            item["page"], item["top"] = where
                    if "url" in item or "page" in item:
                        found.append(item)
            if found:
                links[str(i + 1)] = found
    return {"outline": outline, "links": links}


def figure_pages(root: Path) -> dict[str, dict[str, int]]:
    """{"fig": {"2": 5}, "tab": {...}}: the page each numbered figure or table caption is on (first one wins)."""
    found: dict[str, dict[str, int]] = {"fig": {}, "tab": {}}
    for path in sorted((root / "extract").glob("page-*.txt")):
        try:
            n = int(path.stem.split("-", 1)[1])
            text = path.read_text(encoding="utf-8", errors="replace")
        except (ValueError, OSError):
            continue
        for word, num in _CAPTION.findall(text):
            found["tab" if word.lower().startswith("tab") else "fig"].setdefault(num, n)
    return found


def section_pages(outline: list[dict]) -> dict[str, list]:
    """Numbered bookmarks ("3.2 Results") give 第 3.2 节 links a place to go: {"3.2": [page, top]}."""
    out: dict[str, list] = {}
    for mark in outline:
        m = _SECTION.match(mark["title"])
        if m:
            out.setdefault(m.group(1), [mark["page"], mark["top"]])
    return out


def ensure(ws) -> dict:
    """{"outline": [...], "links": {"3": [...]}, "figures": {...}, "sections": {...}}; empty for papers without a PDF."""
    empty = {"outline": [], "links": {}, "figures": {"fig": {}, "tab": {}}, "sections": {}}
    source = ws.source_pdf
    if not source or not source.is_file():
        return empty
    stat = source.stat()
    identity = [str(source.resolve()), stat.st_size, stat.st_mtime_ns, _VERSION]
    cache = ws.root / "extract" / "pdf-nav.json"
    try:
        saved = json.loads(cache.read_text(encoding="utf-8"))
        nav = saved["nav"] if saved.get("source") == identity else None
    except (OSError, ValueError, KeyError):
        nav = None
    if nav is None:
        try:
            nav = extract(source)
        except Exception:  # Navigation is a reading aid; an odd PDF must still open.
            from ..app.log import log
            log.exception("Could not read PDF outline and links: %s", source.name)
            return empty
        cache.parent.mkdir(parents=True, exist_ok=True)
        write_json_atomic(cache, {"source": identity, "nav": nav})
    return {**nav, "figures": figure_pages(ws.root), "sections": section_pages(nav["outline"])}
