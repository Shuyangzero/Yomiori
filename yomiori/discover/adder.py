"""把检索到的论文放进文献库：能直接下到 PDF 就下，元数据（题名、作者、出处、DOI、摘要）全部自动填好。

下不到 PDF（付费墙、出版社挡下载）时返回 needs_browser，页面再交给取文浏览器：用户在里面打开 PDF，
capture.py 截到 PDF 后还是走这里的 add_pdf，元数据一样自动补。
"""
from __future__ import annotations

import re
import threading

from ..app.log import log
from ..pdf import sources
from ..library import rules
from ..library.rules import kind
from . import scholar

_lock = threading.Lock()


def sha(data: bytes) -> str:
    import hashlib
    return hashlib.sha256(data).hexdigest()


def _norm_doi(doi: str) -> str:
    return (doi or "").strip().lower().replace("https://doi.org/", "")


def _norm_arxiv(aid: str) -> str:
    return re.sub(r"v\d+$", "", (aid or "").lower().replace("arxiv:", "").strip())


def _norm_title(title: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", (title or "").lower())[:120]


class Index:
    """文献库里已有的 DOI / arXiv 编号 / 题名，用来标“已在库中”和去重。"""

    def __init__(self, lib):
        self.lib = lib
        self.doi: dict[str, str] = {}
        self.arxiv: dict[str, str] = {}
        self.title: dict[str, str] = {}
        for it in lib.list():
            meta = it.get("meta_override") or {}
            for d in (it.get("doi"), meta.get("doi")):
                if d:
                    self.doi[_norm_doi(d)] = it["id"]
            if it.get("arxiv"):
                self.arxiv[_norm_arxiv(it["arxiv"])] = it["id"]
            t = _norm_title(meta.get("title_en") or it.get("title_en"))
            if len(t) > 20:
                self.title[t] = it["id"]

    def find(self, rec: dict) -> str:
        return (self.doi.get(_norm_doi(rec.get("doi", ""))) if rec.get("doi") else None) \
            or (self.arxiv.get(_norm_arxiv(rec.get("arxiv", ""))) if rec.get("arxiv") else None) \
            or self.title.get(_norm_title(rec.get("title", "")), "") or ""


def mark(lib, results: list[dict]) -> list[dict]:
    index = Index(lib)
    for r in results:
        r["in_library"] = index.find(r)
    return results


def _download(rec: dict) -> bytes | None:
    """开放获取的 PDF：arXiv、出版社的 OA 链接，最后让 sources 按 DOI 再找一遍（Semantic Scholar、页面元数据）。"""
    tries = []
    if rec.get("arxiv"):
        tries.append(lambda: sources._arxiv_pdf(rec["arxiv"]))
    if rec.get("pdf_url") and not rec.get("arxiv"):
        tries.append(lambda: sources._pdf(rec["pdf_url"]))
    if rec.get("doi") and rec.get("oa") is not False:  # OpenAlex 说不开放的，别再去出版社页面白等一分钟
        tries.append(lambda: sources.fetch(rec["doi"])[0])
    for attempt in tries:
        try:
            data = attempt()
            if data and data.startswith(b"%PDF"):
                return data
        except (sources.SourceError, OSError, ValueError):
            continue
    return None


def add_pdf(app, data: bytes, rec: dict | None, *, tags=(), labels=(), origin: str = "") -> tuple[str, bool]:
    """PDF + 记录 → 入库。rec 为空时从 PDF 第一页认 DOI / arXiv 编号再补元数据。返回 (id, 是否新加)。"""
    rec = rec or {}
    if not rec.get("title"):
        rec = {**_from_pdf(data), **{k: v for k, v in rec.items() if v}}
    if not rec.get("authors") and (rec.get("doi") or rec.get("arxiv")):  # 记录不全：按 DOI / arXiv 编号补齐
        full = scholar.by_doi(rec["doi"]) if rec.get("doi") else _arxiv_record(rec["arxiv"])
        if full:
            rec = {**full, **{k: v for k, v in rec.items() if v}}
    meta = scholar.paper_meta(rec)
    name = (rec.get("arxiv") or re.sub(r"[^\w.-]+", "_", rec.get("doi") or "") or "paper") + ".pdf"
    with _lock:
        ws, fresh = app.lib.create_from_pdf(data, name, meta)
    override = {k: meta[k] for k in ("title_en", "authors", "venue", "year", "doi") if meta.get(k)}

    def apply(item):
        if fresh or not item.get("meta_override"):
            item["meta_override"] = {**override, **(item.get("meta_override") or {})}
        item["tags"] = list(dict.fromkeys([*(item.get("tags") or []), *tags]))
        item["labels"] = list(dict.fromkeys([*(item.get("labels") or []), *labels]))
        if kind(rec) and not item.get("work_type"):
            item["work_type"] = kind(rec)  # 期刊 / 会议 / 预印本：给自动标签规则用
        if origin and fresh:
            item["found_by"] = origin
        return item

    ws.update("item", apply)
    rules.apply(app.lib, ws)
    job = ws.load("job") or {}
    if not (ws.load("paper") or {}).get("meta", {}).get("pages") and job.get("state") not in ("queued", "running"):
        app.jobs.enqueue(ws, translate_after=False)
    log.info("发现：入库 %s %s（%s）", ws.id, rec.get("doi") or rec.get("arxiv") or "", origin or "手动")
    return ws.id, fresh


def _from_pdf(data: bytes) -> dict:
    """只有 PDF：第一页里的 DOI / arXiv 编号 → 记录。"""
    try:
        import pypdfium2 as pdfium
        pdf = pdfium.PdfDocument(data)
        text = pdf[0].get_textpage().get_text_range()[:6000] if len(pdf) else ""
    except Exception:  # noqa: BLE001  读不出文字就只用文件本身
        return {}
    return from_text(text)


def from_text(text: str) -> dict:
    m = re.search(r"arXiv:\s*(\d{4}\.\d{4,5})", text)
    if m:
        return {"arxiv": m.group(1), "title": "", "landing": f"https://arxiv.org/abs/{m.group(1)}", "venue": "arXiv"} | (
            _arxiv_record(m.group(1)) or {})
    d = sources.DOI_RE.search(text)
    if d:
        return scholar.by_doi(d.group(1)) or {"doi": d.group(1)}
    return {}


def _arxiv_record(aid: str) -> dict | None:
    rec = scholar.by_doi(f"10.48550/arXiv.{aid}")
    if rec:
        rec["arxiv"] = aid
    return rec


def add(app, rec: dict, *, tags=(), labels=(), origin: str = "") -> dict:
    """检索结果 → 入库。下不到 PDF 就返回 needs_browser，不建空条目。"""
    found = Index(app.lib).find(rec)
    if found:
        return {"id": found, "new": False}
    data = _download(rec)
    if not data:
        return {"needs_browser": True, "landing": rec.get("landing", "")}
    pid, fresh = add_pdf(app, data, rec, tags=tags, labels=labels, origin=origin)
    return {"id": pid, "new": fresh}
