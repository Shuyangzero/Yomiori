"""检索论文：OpenAlex（期刊、会议、arXiv 预印本都在里面，带开放获取 PDF 链接和被引次数）。

arXiv 自己的检索接口在一些网络下直接 403，OpenAlex 收录 arXiv，所以检索和每日更新都只走 OpenAlex；
PDF 仍然从 arXiv 或出版社直接下载。没有 API key 时 OpenAlex 每个 IP 每天有一份免费额度，够个人用；
在“发现”页的设置里填自己的免费 key 就有单独额度。
"""
from __future__ import annotations

import html
import json
import re
import urllib.parse
from datetime import date, timedelta

from ..pdf import sources
from ..app.i18n import tr

API = "https://api.openalex.org/works"
SELECT = ("id,doi,display_name,publication_year,publication_date,authorships,primary_location,best_oa_location,"
          "open_access,cited_by_count,abstract_inverted_index,type,ids,locations")
ARXIV_DOI = re.compile(r"10\.48550/arxiv\.(.+)$", re.I)
SORTS = {"relevance": "relevance_score:desc", "date": "publication_date:desc", "cited": "cited_by_count:desc"}


class SearchError(ValueError):
    pass


class RateLimited(SearchError):
    pass


def _get(params: dict, key: str = "") -> dict:
    if key:
        params = {**params, "api_key": key}
    url = API + "?" + urllib.parse.urlencode(params)
    try:
        data, _, _ = sources._get(url, "application/json", 30, 20_000_000)
        return json.loads(data)
    except (sources.SourceError, json.JSONDecodeError) as e:
        text = str(e)
        if "429" in text:
            raise RateLimited(tr("OpenAlex 今天的免费额度用完了。在“每日更新”页底部填上 OpenAlex key 就有单独额度")) from None
        raise SearchError(tr("检索失败：{err}", err=text)) from None


def clean_text(s: str) -> str:
    """去掉 JATS / HTML 标签和转义（Crossref 的摘要常常是转义过两次的 HTML）。"""
    for _ in range(2):
        s = re.sub(r"<[^>]+>", " ", html.unescape(s))
    return re.sub(r"\s+", " ", s).strip()


def _abstract(inverted: dict | None) -> str:
    if not inverted:
        return ""
    words: dict[int, str] = {}
    for word, places in inverted.items():
        for p in places:
            words[p] = word
    return clean_text(" ".join(words[i] for i in sorted(words)))


def _arxiv_id(work: dict) -> str:
    doi = (work.get("doi") or "").replace("https://doi.org/", "")
    m = ARXIV_DOI.search(doi)
    if m:
        return re.sub(r"v\d+$", "", m.group(1))
    for loc in work.get("locations") or []:
        url = (loc or {}).get("landing_page_url") or (loc or {}).get("pdf_url") or ""
        m = re.search(r"arxiv\.org/(?:abs|pdf)/(\d{4}\.\d{4,5})", url)
        if m:
            return m.group(1)
    return ""


def _pdf_url(work: dict, arxiv: str) -> str:
    if arxiv:
        return f"https://arxiv.org/pdf/{arxiv}"
    for loc in [work.get("best_oa_location"), *(work.get("locations") or [])]:
        if loc and loc.get("pdf_url"):
            return loc["pdf_url"]
    oa = (work.get("open_access") or {}).get("oa_url") or ""
    return oa if oa.lower().split("?")[0].endswith(".pdf") else ""


def record(work: dict) -> dict:
    """OpenAlex 的一条 → 页面和入库共用的一条记录。"""
    arxiv = _arxiv_id(work)
    doi = (work.get("doi") or "").replace("https://doi.org/", "")
    if arxiv and ARXIV_DOI.search(doi):
        doi = ""  # arXiv 自动分配的 DOI 不算正式发表
    primary = work.get("primary_location") or {}
    venue = ((primary.get("source") or {}).get("display_name") or "")
    if arxiv and not doi:
        venue = "arXiv"
    authors = [((a.get("author") or {}).get("display_name") or "") for a in work.get("authorships") or []]
    authors = [a for a in authors if a]
    landing = (f"https://doi.org/{doi}" if doi else f"https://arxiv.org/abs/{arxiv}" if arxiv
               else primary.get("landing_page_url") or work.get("id", ""))
    return {
        "id": work.get("id", "").rsplit("/", 1)[-1],
        "title": clean_text(work.get("display_name") or ""),
        "authors": authors[:12], "authors_more": max(0, len(authors) - 12),
        "year": work.get("publication_year") or "", "date": work.get("publication_date") or "",
        "venue": venue, "venue_type": (primary.get("source") or {}).get("type") or "",
        "type": work.get("type") or "", "doi": doi, "arxiv": arxiv,
        "cited_by": work.get("cited_by_count") or 0,
        "abstract": _abstract(work.get("abstract_inverted_index")),
        "pdf_url": _pdf_url(work, arxiv), "landing": landing,
        "oa": bool((work.get("open_access") or {}).get("is_oa")),
    }


def search(query: str, page: int = 1, *, year_from: int | None = None, year_to: int | None = None,
           sort: str = "relevance", oa_only: bool = False, key: str = "", per_page: int = 20) -> dict:
    query = (query or "").strip()
    if not query:
        raise SearchError(tr("填要检索的关键词"))
    filters = []
    if year_from:
        filters.append(f"from_publication_date:{int(year_from)}-01-01")
    if year_to:
        filters.append(f"to_publication_date:{int(year_to)}-12-31")
    if oa_only:
        filters.append("is_oa:true")
    params = {"search": query, "per_page": per_page, "page": max(1, int(page)), "select": SELECT,
              "sort": SORTS.get(sort, SORTS["relevance"])}
    if filters:
        params["filter"] = ",".join(filters)
    try:
        data = _get(params, key)
    except SearchError as e:  # 额度用完或连不上：改查 Crossref，页面上说明一句
        res = crossref_search(query, params["page"], year_from=year_from, year_to=year_to, sort=sort, per_page=per_page)
        res["notice"] = str(e) + " " + tr("这次结果来自 Crossref（只有正式发表的论文，没有 arXiv 预印本）。")
        return res
    return {"total": (data.get("meta") or {}).get("count", 0), "page": params["page"],
            "results": dedupe([record(w) for w in data.get("results") or []])}


ZENODO = "S4306400562"  # 大量自动上传的杂项，主题追踪里只会是噪声


def groups(query: str) -> list[list[str]]:
    """'(a OR "b c") AND (d OR e)' → [['a', 'b c'], ['d', 'e']]。每组至少命中一个，所有组都要命中。"""
    out = []
    for part in re.split(r"\s+AND\s+", query.strip()):
        terms = [t.strip('"').strip().lower() for t in re.findall(r'"[^"]+"|[^\s()"]+', part)]
        terms = [t for t in terms if t and t not in ("or", "and", "not")]
        if terms:
            out.append(terms)
    return out


def hits(rec: dict, query: str) -> bool:
    text = " " + re.sub(r"[^a-z0-9]+", " ", (rec.get("title", "") + " " + rec.get("abstract", "")).lower()) + " "
    norm = lambda t: " " + re.sub(r"[^a-z0-9]+", " ", t).strip() + " "  # noqa: E731
    return all(any(norm(t) in text for t in g) for g in groups(query))


def recent(query: str, since: date, *, key: str = "", limit: int = 50) -> tuple[list[dict], str]:
    """主题追踪：标题或摘要命中、发表日期不早于 since 的新论文，新的在前。
    OpenAlex 的检索对 AND/OR 不严格，这里再按检索词逐组核一遍标题和摘要，只留真正命中的。"""
    terms = (query or "").strip()
    if not terms:
        return [], "openalex"
    params = {"filter": f"title_and_abstract.search:{terms},from_publication_date:{since.isoformat()},"
                        f"to_publication_date:{(date.today() + timedelta(days=1)).isoformat()},"
                        f"type:article|preprint|review,primary_location.source.id:!{ZENODO}",
              "per_page": min(limit * 2, 100), "select": SELECT, "sort": "publication_date:desc"}
    try:
        works = _get(params, key).get("results") or []
    except SearchError:
        return crossref_recent(terms, since, limit), "crossref"
    return dedupe([r for r in (record(w) for w in works) if r["title"] and hits(r, terms)])[:limit], "openalex"


# ---------- Crossref：OpenAlex 额度用完或连不上时的后备（只有正式发表的，没有 arXiv 预印本） ----------
CROSSREF = "https://api.crossref.org/works"
CR_SELECT = "DOI,title,author,container-title,issued,published,is-referenced-by-count,abstract,type,link"
CR_SORTS = {"relevance": ("score", "desc"), "date": ("published", "desc"), "cited": ("is-referenced-by-count", "desc")}
CR_TYPES = "type:journal-article,type:proceedings-article,type:posted-content"


def crossref_record(msg: dict) -> dict:
    doi = msg.get("DOI", "")
    parts = ((msg.get("published") or msg.get("issued") or {}).get("date-parts") or [[None]])[0]
    authors = [" ".join(x for x in (a.get("given"), a.get("family")) if x) or a.get("name", "") for a in msg.get("author") or []]
    authors = [a for a in authors if a]
    pdf = next((ln.get("URL", "") for ln in msg.get("link") or []
                if ln.get("content-type") == "application/pdf" and ln.get("intended-application") != "text-mining"), "")
    return {"id": "", "title": clean_text((msg.get("title") or [""])[0]), "authors": authors[:12],
            "authors_more": max(0, len(authors) - 12), "year": parts[0] or "",
            "date": "-".join(f"{p:02d}" if i else str(p) for i, p in enumerate(parts) if p),
            "venue": (msg.get("container-title") or [""])[0],
            "type": {"journal-article": "article", "posted-content": "preprint"}.get(msg.get("type", ""), msg.get("type", "")),
            "doi": doi, "arxiv": "", "cited_by": msg.get("is-referenced-by-count") or 0,
            "abstract": clean_text(msg.get("abstract") or "").removeprefix("Abstract ").strip(),
            "pdf_url": pdf, "landing": f"https://doi.org/{doi}"}


def _crossref(params: dict) -> dict:
    try:
        data, _, _ = sources._get(CROSSREF + "?" + urllib.parse.urlencode(params), "application/json", 40, 20_000_000)
        return json.loads(data)["message"]
    except (sources.SourceError, json.JSONDecodeError, KeyError) as e:
        raise SearchError(tr("检索失败：{err}", err=e)) from None


def dedupe(recs: list[dict]) -> list[dict]:
    """同一篇论文的几个版本（预印本、会议版、期刊版）只留一条：能下 PDF 的、正式发表的、被引多的优先，排在最先出现的位置。"""
    def key(r):
        return re.sub(r"[^0-9a-z一-鿿]+", "", (r.get("title") or "").lower())

    def rank(r):
        return (bool(r.get("pdf_url")), r.get("type") not in ("preprint", "posted-content"), r.get("cited_by") or 0)

    best, order = {}, []
    for r in recs:
        k = key(r) or r.get("id") or id(r)
        if k not in best:
            order.append(k)
            best[k] = r
        elif rank(r) > rank(best[k]):
            best[k] = r
    return [best[k] for k in order]


def crossref_search(query: str, page: int, *, year_from=None, year_to=None, sort="relevance", per_page=20) -> dict:
    filters = [CR_TYPES]
    if year_from:
        filters.append(f"from-pub-date:{int(year_from)}")
    if year_to:
        filters.append(f"until-pub-date:{int(year_to)}-12-31")
    by, order = CR_SORTS.get(sort, CR_SORTS["relevance"])
    msg = _crossref({"query.bibliographic": query, "rows": per_page, "offset": (max(1, page) - 1) * per_page,
                     "filter": ",".join(filters), "sort": by, "order": order, "select": CR_SELECT})
    return {"total": msg.get("total-results", 0), "page": page, "results": dedupe([crossref_record(m) for m in msg.get("items") or []])}


def crossref_recent(query: str, since: date, limit: int = 50) -> list[dict]:
    words = " ".join(t for g in groups(query) for t in g)
    msg = _crossref({"query.bibliographic": words, "rows": 100, "select": CR_SELECT, "sort": "published", "order": "desc",
                     "filter": f"{CR_TYPES},from-pub-date:{since.isoformat()},until-pub-date:{(date.today() + timedelta(days=1)).isoformat()}"})
    return dedupe([r for r in (crossref_record(m) for m in msg.get("items") or []) if r["title"] and hits(r, query)])[:limit]


def by_doi(doi: str, key: str = "") -> dict | None:
    """DOI → 记录：先 OpenAlex，查不到再 Crossref。都查不到返回 None。"""
    doi = doi.strip().replace("https://doi.org/", "")
    try:
        url = f"{API}/doi:{urllib.parse.quote(doi, safe='/')}?select={SELECT}" + (f"&api_key={key}" if key else "")
        data, _, _ = sources._get(url, "application/json", 30, 5_000_000)
        return record(json.loads(data))
    except (sources.SourceError, json.JSONDecodeError):
        pass
    try:
        data, _, _ = sources._get("https://api.crossref.org/works/" + urllib.parse.quote(doi, safe="/"),
                                  "application/json", 30, 5_000_000)
        msg = json.loads(data)["message"]
    except (sources.SourceError, json.JSONDecodeError, KeyError):
        return None
    return crossref_record(msg)


def paper_meta(rec: dict) -> dict:
    """记录 → paper.json 的 meta 字段，和其它导入方式同名。"""
    meta = {"title_en": rec.get("title", ""), "authors": ", ".join(rec.get("authors") or []),
            "year": str(rec.get("year") or ""), "date": rec.get("date", ""), "venue": rec.get("venue", ""),
            "url": rec.get("landing", "")}
    if rec.get("doi"):
        meta["doi"] = rec["doi"]
    if rec.get("arxiv"):
        meta["arxiv"] = "arXiv:" + rec["arxiv"]
    if rec.get("abstract"):
        meta["abstract_en"] = rec["abstract"]
    return {k: v for k, v in meta.items() if v}
