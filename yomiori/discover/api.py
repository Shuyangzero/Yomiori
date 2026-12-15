"""“发现”页的接口：检索、加入文献库、取文浏览器、每日更新的主题与待取全文。"""
from __future__ import annotations

from urllib.parse import parse_qs

from ..app.i18n import tr
from ..pdf import sources
from . import adder, scholar
from .capture import Capture
from .topics import TopicWatch, rec_key


class Discover:
    def __init__(self, app):
        self.app = app
        self.topics = TopicWatch(app)
        self.capture = Capture(app, on_added=self.topics.fulfilled)

    def start(self):
        self.topics.start()

    def close(self):
        self.topics.close()
        self.capture.close()


def _int(v, default=None):
    try:
        return int(v)
    except (TypeError, ValueError):
        return default


def get(app, path: str, query: str):
    d: Discover = app.discover
    q = {k: v[0] for k, v in parse_qs(query).items()}
    if path == "/api/discover/search":
        res = scholar.search(q.get("q", ""), _int(q.get("page"), 1), year_from=_int(q.get("from")), year_to=_int(q.get("to")),
                             sort=q.get("sort", "relevance"), oa_only=q.get("oa") == "1", key=d.topics.key())
        adder.mark(app.lib, res["results"])
        return res
    if path == "/api/discover/state":
        return {**d.topics.public(), "capture": d.capture.status()}
    if path == "/api/discover/capture":
        return d.capture.status()
    return None


def _rec(body: dict) -> dict:
    rec = body.get("rec")
    if not isinstance(rec, dict):
        raise ValueError(tr("缺少论文信息"))
    return {k: rec.get(k) for k in ("id", "title", "authors", "authors_more", "year", "date", "venue", "venue_type", "type", "doi",
                                     "arxiv", "cited_by", "abstract", "pdf_url", "landing", "oa")}


def post(app, path: str, body: dict):
    d: Discover = app.discover
    if path == "/api/discover/add":
        rec = _rec(body)
        tags = [str(body["category"])] if body.get("category") else []
        result = adder.add(app, rec, tags=tags, origin="search")
        if result.get("needs_browser") and body.get("browser") is not False:
            d.capture.open(rec.get("landing") or "", rec, tags=tags, origin="search", key=rec_key(rec))
            result["browser"] = True
        return result
    if path == "/api/discover/open":
        # 打开一条待取全文、一个 DOI，或者随便一个链接（没有对应记录时，截到的 PDF 按它自己的 DOI 补元数据）
        if body.get("rec"):
            rec = _rec(body)
            pending = next((p for p in d.topics.public()["pending"] if p["key"] == rec_key(rec)), None)
            tags = (pending or {}).get("tags") or ([str(body["category"])] if body.get("category") else [])
            d.capture.open(rec.get("landing") or "", rec, tags=tags,
                           origin="topic" if pending else "search", key=rec_key(rec))
            return {"ok": True}
        ref = str(body.get("ref") or "").strip()
        doi = sources.DOI_RE.search(ref)
        if doi and ("doi.org" in ref.lower() or not ref.lower().startswith("http")):
            rec = scholar.by_doi(doi.group(1), d.topics.key()) or {"doi": doi.group(1), "landing": f"https://doi.org/{doi.group(1)}"}
            found = adder.Index(app.lib).find(rec)
            if found:
                return {"id": found, "new": False}
            d.capture.open(rec.get("landing") or f"https://doi.org/{doi.group(1)}", rec, origin="doi", key=rec_key(rec))
            return {"ok": True, "rec": rec}
        if not ref:  # 只开浏览器
            d.capture.open("about:blank")
            return {"ok": True}
        if not ref.lower().startswith(("http://", "https://")):
            ref = "https://" + ref
        d.capture.open(ref)
        return {"ok": True}
    if path == "/api/discover/topics":
        return d.topics.save_topics(body.get("topics"))
    if path == "/api/discover/settings":
        return d.topics.save_settings(body)
    if path == "/api/discover/run":
        return d.topics.run_later(str(body.get("topic") or ""))
    if path == "/api/discover/dismiss":
        return d.topics.dismiss(str(body.get("key") or ""))
    return None


def find_pdf(app, ws) -> dict:
    """文献库里只有网页的条目（待补全文）：在取文浏览器里打开它的出版社页面，自动点全文链接；
    截到这篇的 PDF 就补进这一条（capture.Capture._attach_to_item）。要登录的，用户在那个窗口里登录一次就记住。"""
    item = ws.load("item") or {}
    meta = dict((ws.load("paper") or {}).get("meta", {}))
    meta.update({k: v for k, v in (item.get("meta_override") or {}).items() if v})
    if meta.get("source_type") != "web":
        raise ValueError(tr("这篇已经有 PDF 了"))
    doi = sources.DOI_RE.search(str(meta.get("doi") or ""))
    arxiv = str(meta.get("arxiv") or "").strip()
    url = str(meta.get("url") or "").strip()
    if doi:
        landing = f"https://doi.org/{doi.group(1)}"
    elif arxiv:
        landing = f"https://arxiv.org/abs/{arxiv}"
    elif url.lower().startswith(("http://", "https://")):
        landing = url
    else:
        raise ValueError(tr("这篇没有 DOI 或网址，没法去取 PDF；可以下载后点“上传 PDF”"))
    rec = {"doi": doi.group(1) if doi else "", "arxiv": arxiv, "landing": landing,
           "title": str(meta.get("title_en") or meta.get("display_title") or "")}
    app.discover.capture.open(landing, rec, origin="capture", attach=ws.id)
    return {"ok": True, "landing": landing}


GET = {"/api/discover/search", "/api/discover/state", "/api/discover/capture"}
POST = {"/api/discover/add", "/api/discover/open", "/api/discover/topics", "/api/discover/settings",
        "/api/discover/run", "/api/discover/dismiss"}
