"""拖进来的 PDF 抽完文字后补齐归档，和检索、DOI 导入的结果一样：

1. 按第一页（或已认出的）DOI / arXiv 编号查 OpenAlex / Crossref，补上文献类型（work_type）、出处、年份这些空着的题录；
2. 库里已有同一篇只有题录、没有 PDF 的条目（“待补全文”）时，把它的分类、标签、星标、阅读状态和题录并进这篇，旧条目进回收站；
3. 跑一遍自动标签规则。

查不到、并不了都只记日志，入库照常完成。
"""
from __future__ import annotations

import re

from ..app.log import log
from ..pdf import sources
from . import rules

# 查到的记录只补这些空着的题录（用户改过的在 meta_override 里，不受影响）
FILL = ("authors", "year", "date", "venue", "doi", "arxiv", "abstract_en", "url")
_ARXIV = re.compile(r"arXiv:\s*(\d{4}\.\d{4,5})(?:v\d+)?", re.I)


def norm_doi(doi: str) -> str:
    return re.sub(r"^https?://(dx\.)?doi\.org/", "", (doi or "").strip().lower()).rstrip(".")


def norm_arxiv(aid: str) -> str:
    return re.sub(r"v\d+$", "", (aid or "").lower().replace("arxiv:", "").strip())


def identifiers(lib, ws) -> tuple[str, str]:
    """(DOI, arXiv 编号)：题录里有就用题录的，没有再从第一页文字里认。"""
    s = lib.summary(ws)
    doi, arxiv = norm_doi(s.get("doi") or ""), norm_arxiv(s.get("arxiv") or "")
    if doi or arxiv:
        return doi, arxiv
    first = ws.root / "extract" / "page-001.txt"
    if not first.exists():
        return "", ""
    text = first.read_text(encoding="utf-8", errors="replace")[:6000]
    m = _ARXIV.search(text)
    if m:
        return "", m.group(1)
    d = sources.DOI_RE.search(text)
    return (norm_doi(d.group(1)), "") if d else ("", "")


def lookup(doi: str, arxiv: str) -> dict | None:
    from ..discover import scholar
    try:
        if doi:
            return scholar.by_doi(doi)
        rec = scholar.by_doi(f"10.48550/arXiv.{arxiv}")
        if rec:
            rec["arxiv"] = arxiv
        return rec
    except Exception as e:  # noqa: BLE001  查不到就算了，不挡入库
        log.warning("入库补题录：查不到 %s（%s: %s）", doi or arxiv, type(e).__name__, e)
        return None


def enrich(lib, ws) -> bool:
    """按 DOI / arXiv 编号补文献类型和空着的题录。已经有文献类型（检索、DOI 导入进来的）就不再查。返回是否查到了。"""
    if (ws.load("item") or {}).get("work_type"):
        return False
    doi, arxiv = identifiers(lib, ws)
    if not doi and not arxiv:
        return False
    rec = lookup(doi, arxiv)
    if not rec:
        if doi or arxiv:  # 至少把认出来的编号记上，去重和规则用得到
            ws.update("paper", lambda p: _fill(p, {"doi": doi} if doi else {"arxiv": "arXiv:" + arxiv}))
        return False
    from ..discover import scholar
    meta = scholar.paper_meta(rec)
    if doi and not meta.get("doi"):
        meta["doi"] = doi
    ws.update("paper", lambda p: _fill(p, meta))
    work_type = rules.kind(rec) or ("preprint" if arxiv and not doi else "")
    if work_type:
        ws.update("item", lambda item: item.update(work_type=item.get("work_type") or work_type))
    return True


def _fill(paper: dict, found: dict) -> dict:
    meta = paper.setdefault("meta", {})
    for k in FILL:
        if found.get(k) and not meta.get(k):
            meta[k] = found[k]
    title = found.get("title_en")  # 题名只替换“文件名当题名”这种占位
    if title and (not meta.get("title_en") or meta.get("title_en") == (meta.get("source") or "").removesuffix(".pdf")):
        meta["title_en"] = title
    return paper


def find_card(lib, ws) -> str:
    """库里同一篇（DOI 或 arXiv 编号相同）、还没有 PDF 的条目 id；没有返回空。"""
    doi, arxiv = identifiers(lib, ws)
    if not doi and not arxiv:
        return ""
    for it in lib.list():
        if it["id"] == ws.id or it.get("load_error") or it.get("source_type") != "web":
            continue
        override = it.get("meta_override") or {}
        dois = {norm_doi(d) for d in (it.get("doi"), override.get("doi")) if d}
        aids = {norm_arxiv(a) for a in (it.get("arxiv"), override.get("arxiv")) if a}
        if (doi and doi in dois) or (arxiv and arxiv in aids):
            return it["id"]
    return ""


def merge_card(lib, ws) -> str:
    """有“待补全文”条目就并进这篇。返回并掉的旧条目 id。"""
    pid = find_card(lib, ws)
    if not pid:
        return ""
    try:
        lib.absorb(ws, pid, fresh=True)
    except (KeyError, ValueError, OSError):
        log.warning("入库：并入已有条目 %s 失败", pid, exc_info=True)
        return ""
    log.info("入库：%s 并入了同一篇的题录条目 %s", ws.id, pid)
    return pid


def after_prepare(lib, ws) -> None:
    """抽完文字之后：补题录 → 并掉同一篇的待补全文条目 → 跑自动标签规则。每步出错都不挡入库。"""
    if (ws.load("paper") or {}).get("meta", {}).get("source_type") == "web":
        rules.apply(lib, ws)
        return
    for step in (enrich, merge_card):
        try:
            step(lib, ws)
        except Exception:  # noqa: BLE001
            log.exception("入库归档（%s）出错 %s", step.__name__, ws.id)
    rules.apply(lib, ws)
