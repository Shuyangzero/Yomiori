"""原版 PDF 页上的图、表、公式范围，给“直接读 PDF”的框选吸附用。

不经过模型：用 pdfplumber 读一页的文字和图形，按题注（Figure / Table / 图 / 表）和
行尾公式编号（(1)、(2a)）找范围。结果按页缓存在 extract/page-NNN.visual.json，
源 PDF 变了就重算。找不到可靠范围时宁可少给，用户仍可手动框选。
"""
from __future__ import annotations

import json
import re
import threading
from pathlib import Path

from . import figure_geometry as fg
from ..app.log import log

VERSION = 2  # 2：题注遇到正文就停、公式不带上面的正文行
_LOCK = threading.Lock()
_CAPTION = re.compile(r"^(fig(?:ure)?s?\.?|table|tab\.|图|表)\s*([0-9]+[a-z]?|[IVX]+)\s*[.:：|]?", re.I)
_EQ_NO = re.compile(r"^\(([0-9]+[a-z]?|[A-Z]\.?[0-9]+)\)$")
_MATH_FONT = re.compile(r"CM(MI|SY|EX)|MSBM|Math|Symbol|STIX|Cambria", re.I)


def _lines(page):
    """把词按行合并：[{"box", "text", "words"}]，从上到下。"""
    words = []
    for w in page.extract_words(keep_blank_chars=False, use_text_flow=False, extra_attrs=["fontname", "size"]):
        box = fg._box(w, page)
        if box:
            words.append({**w, "box": box})
    words.sort(key=lambda w: (round(w["box"][1] * 400), w["box"][0]))
    lines = []
    for w in words:
        line = lines[-1] if lines else None
        # 同一行：竖向大半重叠，且水平上紧跟（两栏论文左右栏同高的行要分开）
        if line and min(line["box"][3], w["box"][3]) - max(line["box"][1], w["box"][1]) > .5 * (w["box"][3] - w["box"][1]) \
                and w["box"][0] - line["box"][2] < .04 and w["box"][0] >= line["box"][0]:
            line["words"].append(w)
            line["box"] = fg._bounds([line["box"], w["box"]])
            line["text"] += " " + w["text"]
        else:
            lines.append({"box": list(w["box"]), "text": w["text"], "words": [w]})
    lines.sort(key=lambda l: (l["box"][1], l["box"][0]))
    return lines


def _captions(lines):
    out = []
    for line in lines:
        m = _CAPTION.match(line["text"].strip())
        if not m:
            continue
        head = m.group(1).lower()
        kind = "table" if head.startswith(("tab", "表")) else "figure"
        # 正文里“Figure 3 shows …”也会匹配：题注一般紧跟句号/冒号，或首词是粗体
        bold = "bold" in str(line["words"][0].get("fontname", "")).lower()
        if not (m.group(0).rstrip().endswith((".", ":", "：", "|")) or bold or head in ("图", "表")):
            continue
        out.append({"kind": kind, "num": m.group(2), "box": line["box"], "line": line})
    return out


def _caption_block(cap, lines):
    """题注常有好几行：往下接着行距相近、左边对齐的行。"""
    box = list(cap["box"])
    start = lines.index(cap["line"])
    size = _size(cap["line"])
    gaps = []
    for line in lines[start + 1:start + 24]:  # 经济学论文的表注可能很长
        b = line["box"]
        gap = b[1] - box[3]
        # 题注后面紧跟的正文：字号变了，或者空出比题注行距大得多的一段
        if gap > (max(.006, 2.5 * max(gaps)) if gaps else .012) or b[0] < box[0] - .02 or b[0] > box[2]:
            break
        if size and _size(line) and abs(_size(line) - size) > .6:
            break
        gaps.append(max(gap, 0))
        box = fg._bounds([box, b])
    return box


def _size(line):
    sizes = sorted(float(w.get("size") or 0) for w in line["words"])
    return sizes[len(sizes) // 2] if sizes else 0


def _math_share(line):
    return sum(bool(_MATH_FONT.search(str(w.get("fontname", "")))) for w in line["words"]) / max(1, len(line["words"]))


def _formulas(lines):
    """行尾带 (n) 编号的展示公式。编号离公式远，常被分成单独一行，这里按同一高度把左边的行拼回来。"""
    out = []
    widths = sorted(l["box"][2] - l["box"][0] for l in lines)
    full = min(.7, widths[int(len(widths) * .9)]) if widths else .7  # 这一页正文满行有多宽
    for i, line in enumerate(lines):
        last = line["words"][-1]
        m = _EQ_NO.match(last["text"])
        if not m or last["box"][0] < .5:
            continue
        nb = last["box"]
        body = [w for w in line["words"][:-1]]
        rows = [line]
        for other in lines:
            o = other["box"]
            if other is not line and o[2] <= nb[0] and min(o[3], nb[3]) - max(o[1], nb[1]) > .3 * (nb[3] - nb[1]):
                body += other["words"]
                rows.append(other)
        if not body:
            continue
        mathy = any(_MATH_FONT.search(str(w.get("fontname", ""))) for w in body)
        box = fg._bounds([w["box"] for w in body] + [nb])
        # 正文句子尾巴带 (1) 的不算：公式行通常两侧留白，左端缩进
        if not mathy and box[0] < .16:
            continue
        # 多行公式：往上接着行距很近、没有编号、也不是满行正文的行
        for prev in reversed(lines[max(0, i - 6):i]):
            p = prev["box"]
            if prev in rows or p[3] > box[1] + .002:
                continue
            full_text = p[2] - p[0] > .9 * full and _math_share(prev) < .5  # 满行正文，夹着行内公式也算
            if box[1] - p[3] > .014 or p[2] < box[0] or p[0] > box[2] \
                    or _EQ_NO.match(prev["words"][-1]["text"]) or full_text:
                break
            box = fg._bounds([box, p])
        out.append({"kind": "formula", "num": m.group(1), "box": _pad(box, .004)})
    return out


def _pad(box, d):
    return [max(0, box[0] - d), max(0, box[1] - d), min(1, box[2] + d), min(1, box[3] + d)]


def _table_from_rules(page, cap, cap_box):
    """没有成块图形的表（常见的三线表）：题注下方连续的横线就是表的范围。"""
    rules = []
    for obj in page.lines + page.rects:
        b = fg._box(obj, page)
        if b and b[3] - b[1] < .004 and b[2] - b[0] > .08 and b[1] > cap_box[1] - .01 \
                and min(b[2], cap_box[2] + .3) - max(b[0], cap_box[0] - .3) > 0:
            rules.append(b)
    rules.sort(key=lambda b: b[1])
    if len(rules) < 2:
        return None
    picked = [rules[0]]
    if rules[0][1] - cap_box[3] > .15:
        return None
    for b in rules[1:]:
        if b[1] - picked[-1][3] > .25:
            break
        picked.append(b)
    if len(picked) < 2:
        return None
    return fg._bounds(picked + [cap_box])


def detect(page) -> list[dict]:
    lines = _lines(page)
    captions = _captions(lines)
    for cap in captions:
        cap["block"] = _caption_block(cap, lines)
    cap_boxes = [c["block"] for c in captions]
    # 正文行（不含题注）当遮挡：避免把行内小图标、下划线当成图
    body = [l["box"] for l in lines if not any(fg._covered(l["box"], [c], .8) for c in cap_boxes)
            and l["box"][2] - l["box"][0] > .25]
    try:
        graphics, small = fg._graphics(page, body, cap_boxes, lambda b: b)
    except Exception:  # noqa: BLE001
        log.exception("读取 PDF 图形失败")
        graphics, small = [], []
    aspect = page.width / page.height
    groups = [g for g in fg._groups(graphics + small, aspect, .02)
              if fg._area(g) >= .006 and g[2] - g[0] >= .06 and g[3] - g[1] >= .03
              and any(fg._overlap(g, x) for x in graphics)]

    regions, used = [], set()
    for g in sorted(groups, key=fg._area, reverse=True):
        best, best_d = None, .12
        for i, cap in enumerate(captions):
            if i in used:
                continue
            c = cap["block"]
            below = c[1] >= g[3] - .02  # 图在上、题注在下
            above = c[3] <= g[1] + .02  # 表常是题注在上
            if not (below or above) or min(g[2], c[2]) - max(g[0], c[0]) < -.02:
                continue
            d = fg._distance(g, c, aspect)
            if d < best_d:
                best, best_d = i, d
        if best is None:
            if any(fg._covered(g, [r["box"]], .7) for r in regions):
                continue
            regions.append({"kind": "figure", "num": "", "box": _pad(g, .006)})
            continue
        used.add(best)
        cap = captions[best]
        regions.append({"kind": cap["kind"], "num": cap["num"], "box": _pad(fg._bounds([g, cap["block"]]), .006)})

    for i, cap in enumerate(captions):
        if i in used or cap["kind"] != "table":
            continue
        box = _table_from_rules(page, cap, cap["block"])
        if box:
            regions.append({"kind": "table", "num": cap["num"], "box": _pad(box, .006)})

    # 同一张图分成上下几块（子图）时，没题注的块并进紧挨着的有题注的那块
    merged = True
    while merged:
        merged = False
        for loose in [r for r in regions if not r["num"]]:
            for r in regions:
                b, l = r["box"], loose["box"]
                if r is loose or min(b[2], l[2]) - max(b[0], l[0]) <= 0                         or max(l[1] - b[3], b[1] - l[3]) > .04:
                    continue
                r["box"] = fg._bounds([b, l])
                if not r["num"] and loose["num"]:
                    r.update(kind=loose["kind"], num=loose["num"])
                regions.remove(loose)
                merged = True
                break
            if merged:
                break

    taken = [r["box"] for r in regions]
    regions += [f for f in _formulas(lines) if not fg._covered(f["box"], taken, .5)]
    for r in regions:
        r["box"] = [round(v, 4) for v in r["box"]]
    regions.sort(key=lambda r: (r["box"][1], r["box"][0]))
    return regions


def page_regions(root: Path, source: Path, number: int) -> list[dict]:
    cache = root / "extract" / f"page-{number:03d}.visual.json"
    stat = source.stat()
    identity = f"{stat.st_size}:{stat.st_mtime_ns}"
    with _LOCK:
        try:
            saved = json.loads(cache.read_text(encoding="utf-8"))
            if saved.get("v") == VERSION and saved.get("source") == identity:
                return saved["regions"]
        except (OSError, ValueError, KeyError, AttributeError):
            pass
        regions = []
        if number not in fg._unsafe_pages(source, [number]):  # 超大表单流解析会卡住，宁可不给
            import pdfplumber
            try:
                with pdfplumber.open(source, pages=[number]) as pdf:
                    if pdf.pages:
                        page = pdf.pages[0]
                        try:
                            regions = detect(page)
                        finally:
                            page.close()
            except Exception:  # noqa: BLE001
                log.exception("识别 PDF 图表范围失败 %s 第 %s 页", root, number)
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps({"v": VERSION, "source": identity, "regions": regions}, ensure_ascii=False),
                         encoding="utf-8")
        return regions
