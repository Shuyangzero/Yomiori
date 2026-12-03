"""AI 划重点：模型读原版 PDF 的文字，提出要划哪些原话；读者确认后才变成自己的划线。

思路借自 PaperRead 的智慧标注（MIT，YuriyLin、LiangXiLin）：两种笔、四种颜色各有含义，三档密度，
模型给的原话必须能在页面上逐字找到，找不到的丢掉；和读者已有划线重叠的不再提。
这里改成按原版 PDF 定位：每条建议记页码和这几行在页面上的位置（相对页宽高的 0–1 坐标），
和读者在原页上手动划线存的格式一样，接受后就是一条普通的原页划线。

候选和进度存在论文文件夹的 smart-marks.json；reader.json 仍只由页面经 ops 写。
"""
from __future__ import annotations

import json
import re
import tempfile
import threading
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from uuid import uuid4

from ..app import config
from ..app.i18n import tr
from ..app.log import log
from ..engines import engines, model_json
from ..library.store import Workspace, now_iso, read_json, write_json_atomic
from ..translate import langs
from . import chat_models

FILE = "smart-marks.json"
COLORS = ("yellow", "green", "blue", "pink")
PENS = ("highlight", "underline")

# 颜色的含义：荧光笔标整句，下划线标词和短语。界面图例和提示词共用。
MEANING = {
    "highlight": {
        "yellow": ("核心主张", "核心贡献、主要论点和结论的完整句子"),  # i18n-ok 提示词
        "green": ("方法与证据", "方法设计、关键步骤和主要实验结果的句子"),  # i18n-ok
        "blue": ("背景与定义", "研究问题、关键定义和基本假设的句子"),  # i18n-ok
        "pink": ("局限与问题", "作者承认的局限、适用条件和没解决的问题"),  # i18n-ok
    },
    "underline": {
        "yellow": ("关键概念", "核心概念、模型名和专有名词（2～8 个词）"),  # i18n-ok
        "green": ("数据指标", "具体数值、提升幅度和评价指标"),  # i18n-ok
        "blue": ("对比与引用", "基线方法、理论名称和重要的引用"),  # i18n-ok
        "pink": ("存疑之处", "推断过强、证据不足或前后矛盾的说法"),  # i18n-ok
    },
}

# 密度：每多少字给一条，每段至少、至多几条
INTENSITY = {
    "concise": (900, 2, 8, "只标最关键的：每页一两处，优先核心主张和最重要的数据。宁缺毋滥。"),  # i18n-ok 提示词
    "standard": (450, 4, 16, "各类重点都照顾到：每页两三处，荧光笔和下划线搭配使用。"),  # i18n-ok
    "detailed": (250, 8, 28, "细读用：每页三到五处，除了论点和方法句，也标出重要的术语、数据、基线和存疑之处。"),  # i18n-ok
}

CHUNK_CHARS = 7000
PAGE_CHARS = 9000      # 单页最多送这么多字
MAX_CANDIDATES = 400
WORKERS = 3
_REFS = re.compile(r"^\s*(?:\d+\.?\s*)?(references|bibliography|参考文献|參考文獻)\s*$", re.I | re.M)

_lock = threading.Lock()
_runs: dict[str, threading.Event] = {}


# ---------- 文件 ----------

def _path(ws: Workspace) -> Path:
    return ws.root / FILE


def load(ws: Workspace) -> dict:
    data = read_json(_path(ws), None)
    if not isinstance(data, dict):
        data = {"state": "idle", "candidates": []}
    if data.get("state") in ("queued", "running") and ws.id not in _runs:
        data.update(state="error", error=tr("上次划重点被中断了，可以重新开始"))
    data.setdefault("candidates", [])
    return data


def _save(ws: Workspace, fn) -> dict:
    with _lock:
        data = read_json(_path(ws), None)
        if not isinstance(data, dict):
            data = {"state": "idle", "candidates": []}
        data.setdefault("candidates", [])
        fn(data)
        data["at"] = now_iso()
        write_json_atomic(_path(ws), data)
        return data


def busy() -> bool:
    with _lock:
        return bool(_runs)


# ---------- 页面文字和逐字坐标 ----------

def _norm_char(ch: str) -> str:
    """只留字母、数字和汉字，统一大小写；连字 ﬁ 展开成两个字母，指向同一个字符框。"""
    return "".join(c for c in unicodedata.normalize("NFKC", ch).lower() if c.isalnum())


def _ensure_extract(ws: Workspace) -> Path:
    extract = ws.root / "extract"
    if not any(extract.glob("page-*.chars.json")):
        source = ws.source_pdf
        if not source or not source.is_file():
            raise ValueError(tr("这篇没有原版 PDF，没法在原页上划重点"))
        from ..pdf.pdfwork import extract_text
        extract_text(source, extract)
    return extract


def _page_numbers(extract: Path) -> list[int]:
    out = []
    for path in extract.glob("page-*.chars.json"):
        try:
            out.append(int(path.name[5:8]))
        except ValueError:
            continue
    return sorted(out)


def page_stream(extract: Path, n: int):
    """(连起来的规范化文字, 每个字对应 chars 里第几个, chars)。chars 每项是 [字, x0, y0, x1, y1]。"""
    path = extract / f"page-{n:03d}.chars.json"
    try:
        chars = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    text, idx = [], []
    for k, c in enumerate(chars):
        if not isinstance(c, list) or len(c) < 5:
            continue
        for t in _norm_char(str(c[0])):
            text.append(t)
            idx.append(k)
    return "".join(text), idx, chars


def _page_text(extract: Path, n: int) -> str:
    """给模型看的这一页文字：行尾连字符接回去，空白压成一个。"""
    try:
        text = (extract / f"page-{n:03d}.txt").read_text(encoding="utf-8", errors="replace")
    except OSError:
        st = page_stream(extract, n)
        text = "".join(str(c[0]) for c in st[2]) if st else ""
    text = re.sub(r"(\w)-\r?\n(\w)", r"\1\2", text)
    text = re.sub(r"[ \t]*\r?\n[ \t]*", "\n", text)
    return re.sub(r"[ \t]+", " ", text).strip()


def _rects(chars, idx, a: int, b: int) -> list[list[float]]:
    """命中的字符按行并成矩形 [左, 上, 宽, 高]（相对页宽高）；同一行隔得远的（分栏）各算一块。"""
    boxes = []
    for k in sorted(set(idx[a:b])):
        c = chars[k]
        x0, y0, x1, y1 = (float(v) for v in c[1:5])
        if x1 > x0 and y1 > y0:
            boxes.append([x0, y0, x1, y1])
    boxes.sort(key=lambda r: ((r[1] + r[3]) / 2, r[0]))
    lines: list[list[float]] = []
    for r in boxes:
        h = r[3] - r[1]
        line = next((l for l in reversed(lines[-4:])
                     if abs((l[1] + l[3]) / 2 - (r[1] + r[3]) / 2) < min(h, l[3] - l[1]) * .6
                     and r[0] - l[2] < h * 2.5 and l[0] - r[2] < h * 2.5), None)
        if line:
            line[0], line[1], line[2], line[3] = min(line[0], r[0]), min(line[1], r[1]), max(line[2], r[2]), max(line[3], r[3])
        else:
            lines.append(r[:])
    return [[round(l, 4), round(t, 4), round(r - l, 4), round(bt - t, 4)] for l, t, r, bt in lines[:60]]


def locate(extract: Path, quote: str, page: int, pages: set[int], cache: dict) -> tuple[int, list[list[float]]] | None:
    """在给出的页（以及前后一页）上找这句原话；先整句精确找，找不到再用头尾各一截夹住。"""
    q = _norm_char(quote)
    if len(q) < 3:
        return None
    order = [page] + [p for p in (page - 1, page + 1) if p in pages]
    for n in order:
        if n not in cache:
            cache[n] = page_stream(extract, n)
        st = cache[n]
        if not st:
            continue
        text, idx, chars = st
        at = text.find(q)
        if at >= 0:
            return n, _rects(chars, idx, at, at + len(q))
        if len(q) >= 40:  # 模型改了中间几个字：头尾都在、长度相近也认
            head, tail = q[:12], q[-12:]
            start = text.find(head)
            while start >= 0:
                end = text.find(tail, start + len(head))
                if end >= 0 and abs((end + len(tail) - start) - len(q)) <= max(12, len(q) * .15):
                    return n, _rects(chars, idx, start, end + len(tail))
                start = text.find(head, start + 1)
    return None


# ---------- 分段和提示词 ----------

def _chunks(extract: Path, pages: list[int]) -> list[list[tuple[int, str]]]:
    out, cur, size = [], [], 0
    for n in pages:
        text = _page_text(extract, n)
        refs = _REFS.search(text)
        stop = bool(refs)
        if refs:
            text = text[:refs.start()].strip()
        text = text[:PAGE_CHARS]
        if len(text) > 80:
            if cur and size + len(text) > CHUNK_CHARS:
                out.append(cur)
                cur, size = [], 0
            cur.append((n, text))
            size += len(text)
        if stop:  # 参考文献往后不标
            break
    if cur:
        out.append(cur)
    return out


def _legend() -> str:
    lines = []
    for pen, title in (("highlight", "荧光笔（highlight）标完整的句子："), ("underline", "下划线（underline）只标句子里的词或短语：")):  # i18n-ok 提示词
        lines.append(title)
        lines += [f"  - {color}：{name}，{desc}" for color, (name, desc) in MEANING[pen].items()]
    return "\n".join(lines)


def prompt(meta: dict, chunk: list[tuple[int, str]], intensity: str, focus: str) -> str:
    per, lo, hi, guide = INTENSITY[intensity]
    size = sum(len(t) for _, t in chunk)
    want = max(lo, min(hi, round(size / per)))
    title = meta.get("title_en") or meta.get("title_zh") or ""
    pages = "\n\n".join(f"=== 第 {n} 页 ===\n{text}" for n, text in chunk)  # i18n-ok 提示词
    return (
        f"你在帮读者给论文《{title}》划重点。下面是原版 PDF 第 {chunk[0][0]}–{chunk[-1][0]} 页的文字。\n"  # i18n-ok
        f"{guide}这一段大约标 {want} 处，最多 {hi} 处。\n\n"  # i18n-ok
        f"{_legend()}\n\n"
        + (f"读者这次特别关注：{focus}\n\n" if focus else "")  # i18n-ok
        + "要求：\n"  # i18n-ok
        "1. quote 必须从下面的文字里逐字复制，保持原文语言，不翻译、不改写、不用省略号拼接，不跨段落。\n"  # i18n-ok
        "2. 荧光笔一次标一句（不超过两句）；下划线只标 2～8 个词。\n"  # i18n-ok
        "3. 不标标题、页眉页脚、图表里的数字、公式本身和参考文献。\n"  # i18n-ok
        f"4. why 用{langs.reply_lang(meta)}一句话说明为什么值得标，不超过 30 字。\n"  # i18n-ok
        "只输出 JSON，不要别的文字：\n"  # i18n-ok
        '{"marks": [{"page": 页码, "pen": "highlight 或 underline", "color": "yellow/green/blue/pink", "quote": "原话", "why": "理由"}]}\n\n'  # i18n-ok
        + pages
    )


# ---------- 候选 ----------

def _overlap(a: list[float], b: list[float]) -> float:
    w = min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0])
    h = min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1])
    if w <= 0 or h <= 0:
        return 0.0
    return (w * h) / max(1e-9, min(a[2] * a[3], b[2] * b[3]))


def _covered(page: int, rects: list, taken: list[tuple[int, list]]) -> bool:
    """这条和已有的（读者的划线或已收下的候选）大半重叠"""
    for p, other in taken:
        if p != page:
            continue
        hit = sum(1 for r in rects if any(_overlap(r, o) > .5 for o in other))
        if hit and hit >= len(rects) * .5:
            return True
    return False


def _user_marks(ws: Workspace) -> list[tuple[int, list]]:
    out = []
    for n in (ws.load("reader").get("notes") or {}).values():
        pdf = n.get("pdf") if isinstance(n, dict) and not n.get("deleted") else None
        if isinstance(pdf, dict) and isinstance(pdf.get("rects"), list):
            out.append((pdf.get("page"), pdf["rects"]))
    return out


def _candidates(raw, extract: Path, chunk_pages: set[int], all_pages: set[int], cache: dict) -> list[dict]:
    marks = raw.get("marks") if isinstance(raw, dict) else raw
    out = []
    for m in marks if isinstance(marks, list) else []:
        if not isinstance(m, dict):
            continue
        quote = re.sub(r"\s+", " ", str(m.get("quote") or "")).strip()
        pen = m.get("pen") if m.get("pen") in PENS else "highlight"
        color = m.get("color") if m.get("color") in COLORS else "yellow"
        try:
            page = int(m.get("page"))
        except (TypeError, ValueError):
            page = min(chunk_pages)
        if page not in chunk_pages:
            page = min(chunk_pages, key=lambda p: abs(p - page))
        if not quote or len(quote) > 600 or "…" in quote or "..." in quote:
            continue
        hit = locate(extract, quote, page, all_pages, cache)
        if not hit or not hit[1]:
            continue
        out.append({"id": "sm" + uuid4().hex[:12], "page": hit[0], "rects": hit[1], "quote": quote[:600], "pen": pen,
                    "color": color, "label": MEANING[pen][color][0], "why": str(m.get("why") or "").strip()[:200],
                    "status": "pending"})
    return out


# ---------- 运行 ----------

def start(ws: Workspace, body: dict) -> dict:
    intensity = body.get("intensity") if body.get("intensity") in INTENSITY else "standard"
    focus = str(body.get("focus") or "").strip()[:300]
    extract = _ensure_extract(ws)
    every = _page_numbers(extract)
    if not every:
        raise ValueError(tr("这份 PDF 抽不出文字（可能是扫描件），没法划重点"))
    lo, hi = every[0], every[-1]
    if isinstance(body.get("pages"), list) and len(body["pages"]) == 2:
        try:
            lo, hi = sorted(int(v) for v in body["pages"])
        except (TypeError, ValueError):
            raise ValueError(tr("页码范围不对")) from None
    pages = [n for n in every if lo <= n <= hi]
    chunks = _chunks(extract, pages)
    if not chunks:
        raise ValueError(tr("这几页没有可划的正文"))
    ecfg, m = chat_models.engine_cfg(config.load(), body.get("model") or None)
    if ecfg.get("engine") in (None, "", "none"):
        raise ValueError(tr("先在设置里配置问 AI 用的模型"))
    with _lock:
        if ws.id in _runs:
            raise ValueError(tr("正在划重点，等这一轮做完"))
        cancel = _runs[ws.id] = threading.Event()

    def reset(data):
        keep = [c for c in data["candidates"] if c.get("status") == "pending" and not (lo <= c.get("page", 0) <= hi)]
        data.update(state="running", done=0, total=len(chunks), error="", message="", intensity=intensity, focus=focus,
                    pages=[pages[0], pages[-1]], model=chat_models.label(m), candidates=keep, started=now_iso())
    data = _save(ws, reset)
    threading.Thread(target=_run, args=(ws, ecfg, chunks, intensity, focus, set(every), cancel),
                     name="smart-marks-" + ws.id, daemon=True).start()
    return data


def _run(ws: Workspace, ecfg: dict, chunks, intensity: str, focus: str, all_pages: set[int], cancel: threading.Event):
    meta = ws.load("paper").get("meta", {})
    extract = ws.root / "extract"
    engine = ecfg.get("engine")
    if engine in engines.CLI_ENGINES and isinstance(ecfg.get(engine), dict):
        ecfg[engine]["lean"] = True  # 只要一段 JSON，不用读文件和工具
    failures = []

    def one(chunk):
        if cancel.is_set():
            return
        with tempfile.TemporaryDirectory(prefix="yomiori-marks-") as tmp:
            raw, _ = model_json.extract(engines.run(ecfg, prompt(meta, chunk, intensity, focus), Path(tmp), cancel=cancel))
        found = _candidates(raw, extract, {n for n, _ in chunk}, all_pages, {})

        def add(data):
            taken = _user_marks(ws) + [(c["page"], c["rects"]) for c in data["candidates"] if c.get("status") != "rejected"]
            for c in found:
                if len(data["candidates"]) >= MAX_CANDIDATES:
                    break
                if not _covered(c["page"], c["rects"], taken):
                    data["candidates"].append(c)
                    taken.append((c["page"], c["rects"]))
            data["candidates"].sort(key=lambda c: (c["page"], c["rects"][0][1] if c["rects"] else 0))
            data["done"] = int(data.get("done", 0)) + 1
        _save(ws, add)

    def guarded(chunk):
        try:
            one(chunk)
        except engines.Cancelled:
            pass
        except Exception as e:  # noqa: BLE001  一段失败不拖累其余
            log.exception("划重点出错 %s 第 %s 页起", ws.id, chunk[0][0])
            failures.append(str(e)[:300])
            _save(ws, lambda d: d.update(done=int(d.get("done", 0)) + 1))

    def finish(data):
        n = sum(1 for c in data["candidates"] if c.get("status") == "pending")
        if cancel.is_set():
            data.update(state="cancelled", message=tr("已停止，留下 {n} 条建议", n=n))
        elif failures and len(failures) == len(chunks):
            data.update(state="error", error=failures[0], message="")
        else:
            data.update(state="done", error=failures[0] if failures else "",
                        message=tr("找到 {n} 处可划的重点", n=n) + (tr("（{k} 段没成功）", k=len(failures)) if failures else ""))

    try:
        with ThreadPoolExecutor(max_workers=WORKERS, thread_name_prefix="smart-marks") as pool:
            list(pool.map(guarded, chunks))
        _save(ws, finish)  # 先写完结果再离开 _runs：不然 load() 会在这一瞬间把它当成“被中断了”
    finally:
        with _lock:
            _runs.pop(ws.id, None)


def stop(ws: Workspace) -> dict:
    with _lock:
        ev = _runs.get(ws.id)
    if ev:
        ev.set()
    return load(ws)


def mark(ws: Workspace, body: dict) -> dict:
    """读者收下（accepted）或忽略（rejected）了哪些；clear 清掉所有已处理的和没处理的。"""
    ids = body.get("ids")
    status = body.get("status")
    if body.get("clear"):
        return _save(ws, lambda d: d.update(candidates=[], state="idle" if ws.id not in _runs else d.get("state"), message=""))
    if status not in ("accepted", "rejected", "pending") or not isinstance(ids, list):
        raise ValueError(tr("参数不对"))
    wanted = {str(i) for i in ids[:MAX_CANDIDATES]}

    def apply(data):
        for c in data["candidates"]:
            if c.get("id") in wanted:
                c["status"] = status
    return _save(ws, apply)


def legend() -> list[dict]:
    return [{"pen": pen, "color": color, "label": tr(name)} for pen in PENS for color, (name, _) in MEANING[pen].items()]
