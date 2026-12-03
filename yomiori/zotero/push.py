"""把文献库推进 Zotero：连同 PDF、分类、标签、论文笔记。

Zotero 开着时，它在 127.0.0.1:23119 有个给浏览器插件用的本地接口。/connector/import 收一份文件，
用 Zotero 自己的导入器导入，和“文件 → 导入”是同一条路：Zotero RDF 里的 z:Collection 会建成分类，
附件写成 file:/// 地址时 Zotero 把 PDF 复制进自己的 storage。所以一次请求就能把整批带 PDF 送过去，
分类树也只建一次（分批送会重复建分类）。

Zotero 没开时，导出成文件夹：Yomiori.rdf + files/ 里的 PDF（相对路径），在 Zotero 里“文件 → 导入”选这个 .rdf。

放进 Zotero 时，所有东西都在一个“Yomiori 导入 日期”分类下面，免得和 Zotero 里原有的分类搅在一起。
Zotero 里已经有的（DOI、arXiv 编号或标题相同）跳过，所以从 Zotero 迁来又推回去不会重复。

字段写法按 Zotero 的 RDF 导入器（zotero/translators 的 RDF.js）实际读的来：
DOI 写成 dc:identifier “DOI …”，期刊名用 prism:publicationName，arXiv 编号放进“其他”（extra）。"""
from __future__ import annotations

import json
import re
import shutil
import threading
import urllib.error
import urllib.request
import uuid
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from ..app.i18n import tr
from ..app.log import log
from . import locate, reader

HOST = "http://127.0.0.1:23119"
ZOTERO_TYPES = {  # Zotero 的条目类型（迁过来的论文带着 zotero_type，原样送回去）
    "artwork", "audioRecording", "bill", "blogPost", "book", "bookSection", "case", "computerProgram", "conferencePaper",
    "dataset", "dictionaryEntry", "document", "email", "encyclopediaArticle", "film", "forumPost", "hearing", "instantMessage",
    "interview", "journalArticle", "letter", "magazineArticle", "manuscript", "map", "newspaperArticle", "patent", "podcast",
    "preprint", "presentation", "radioBroadcast", "report", "standard", "statute", "thesis", "tvBroadcast", "videoRecording", "webpage",
}
CONF = re.compile(r"\b(conference|proceedings|workshop|symposium|neurips|nips|icml|iclr|acl|emnlp|naacl|cvpr|iccv|eccv|aaai|ijcai|kdd|sigir|www|chi)\b", re.I)
PREPRINT = re.compile(r"^(arxiv|openreview|biorxiv|medrxiv|corr|ssrn)\b", re.I)
ARXIV_ID = re.compile(r"(\d{4}\.\d{4,5}|[a-z\-]+(?:\.[A-Z]{2})?/\d{7})", re.I)


@dataclass
class Paper:
    id: str
    meta: dict                          # 文献库摘要里的元数据（标题、作者、年份、venue、doi、arxiv、url、摘要……）
    cats: list[str] = field(default_factory=list)    # 分类路径（item.json 的 tags）
    labels: list[str] = field(default_factory=list)  # 标签
    note: str = ""                      # 整篇的论文笔记
    pdf: Path | None = None
    missing: str = ""                   # 有 PDF 但读不到时的原因


# ---------- 从文献库收集 ----------
def collect(lib, ids: list[str] | None = None) -> list[Paper]:
    want = set(ids or [])
    out = []
    for ws in lib.all():
        if want and ws.id not in want:
            continue
        try:
            s = lib.summary(ws)
            meta = dict((ws.load("paper") or {}).get("meta", {}))
            item = ws.load("item") or {}
            meta.update({k: v for k, v in (item.get("meta_override") or {}).items() if v})
            note = ((ws.load("reader") or {}).get("paper_note") or {}).get("body", "")
        except Exception as e:  # noqa: BLE001  坏了的一篇不挡其他篇
            log.warning("推送到 Zotero：跳过读不了的 %s：%s", ws.id, e)
            continue
        m = {k: s.get(k, "") for k in ("title_en", "title_zh", "authors", "year", "date", "venue", "doi", "arxiv", "url")}
        m["abstract"] = meta.get("abstract_en", "") or s.get("abstract", "")
        m["zotero_type"] = meta.get("zotero_type", "")
        m["source_type"] = s.get("source_type", "pdf")
        p = Paper(id=ws.id, meta=m, cats=list(s.get("tags") or []), labels=list(s.get("labels") or []), note=note or "")
        if m["source_type"] != "web":
            try:
                pdf = ws.source_pdf
                if pdf.is_file():
                    p.pdf = pdf
            except (ValueError, OSError) as e:
                p.missing = str(e)
        out.append(p)
    return out


# ---------- Zotero 里已经有的 ----------
def _norm_title(t: str) -> str:
    return re.sub(r"[\W_]+", "", (t or "").lower())


def _arxiv(v: str) -> str:
    m = ARXIV_ID.search(v or "")
    return m.group(1).lower() if m else ""


def _doi(v: str) -> str:
    return re.sub(r"^(https?://(dx\.)?doi\.org/|doi:\s*)", "", (v or "").strip(), flags=re.I).lower()


def keys(meta: dict) -> set[str]:
    out = set()
    if _doi(meta.get("doi", "")):
        out.add("doi:" + _doi(meta["doi"]))
    if _arxiv(meta.get("arxiv", "")):
        out.add("arxiv:" + _arxiv(meta["arxiv"]))
    t = _norm_title(meta.get("title_en", ""))
    if len(t) >= 12:  # 太短的标题（“Introduction”）不拿来比
        out.add("title:" + t)
    return out


def in_zotero() -> tuple[set[str], str]:
    """Zotero 里已有条目的 DOI / arXiv / 标题键，和读的是哪个数据目录。找不到 Zotero 就空。"""
    for c in locate.candidates():
        try:
            snap = reader.read(c["path"], c.get("base", ""))
        except (ValueError, OSError) as e:
            log.info("推送到 Zotero：读不了 %s 来查重：%s", c["path"], e)
            continue
        found: set[str] = set()
        for e in snap.entries:
            found |= keys(e.meta)
        return found, c["path"]
    return set(), ""


# ---------- 写 Zotero RDF ----------
def _x(v) -> str:
    s = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f￾￿]", "", str(v or "").strip())
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def _f(tag: str, v) -> str:
    return f"    <{tag}>{_x(v)}</{tag}>\n" if str(v or "").strip() else ""


def item_type(m: dict) -> str:
    zt = m.get("zotero_type", "")
    if zt in ZOTERO_TYPES:
        return zt
    if m.get("source_type") == "web":
        return "webpage"
    venue = (m.get("venue") or "").strip()
    if PREPRINT.match(venue) or (not venue and m.get("arxiv")):
        return "preprint"
    return "conferencePaper" if CONF.search(venue) else "journalArticle"


def _person(name: str) -> str:
    name = name.strip()
    parts = name.split()
    if re.search(r"[㐀-鿿]", name) or len(parts) < 2:
        body = _f("foaf:surname", name)  # 中文名、单名：整个放在姓里（Zotero 存成单字段）
    else:
        body = _f("foaf:surname", parts[-1]) + _f("foaf:givenName", " ".join(parts[:-1]))
    return "      <rdf:li><foaf:Person>\n" + body.replace("    <", "        <") + "      </foaf:Person></rdf:li>\n"


def _authors(s: str) -> list[str]:
    return [a.strip() for a in re.split(r",|;|\s+and\s+|、|，", s or "") if a.strip()]


def _date(m: dict) -> str:
    d = (m.get("date") or "").strip()
    return d if re.fullmatch(r"\d{4}(-\d{2}){0,2}", d) else (m.get("year") or "")


def _inline(s: str) -> str:
    s = _x(s)
    s = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", s)
    s = re.sub(r"(?<![*\w])\*(?!\s)(.+?)(?<!\s)\*(?![*\w])", r"<em>\1</em>", s)
    return re.sub(r"`([^`]+)`", r"<code>\1</code>", s)


def _note_html(text: str) -> str:
    """论文笔记是 Markdown，Zotero 笔记是 HTML：段落、列表、粗体、斜体、代码。"""
    out = []
    for para in [p.strip() for p in re.split(r"\n\s*\n", text.strip()) if p.strip()]:
        lines, plain, items = para.splitlines(), [], []

        def flush():
            if plain:
                out.append("<p>" + "<br/>".join(_inline(x) for x in plain) + "</p>")
                plain.clear()
            if items:
                out.append("<ul>" + "".join(f"<li>{_inline(x)}</li>" for x in items) + "</ul>")
                items.clear()
        for line in lines:
            m = re.match(r"\s*[-*•]\s+(.*)", line)
            if m:
                if plain:
                    flush()
                items.append(m.group(1))
            else:
                if items:
                    flush()
                plain.append(line.strip())
        flush()
    return "".join(out)


def rdf(papers: list[Paper], resource, root_name: str) -> str:
    """resource(序号, Paper) -> 附件的 rdf:resource（file:/// 地址或相对路径），None 表示不带 PDF。"""
    out = ['<?xml version="1.0" encoding="UTF-8"?>\n<rdf:RDF\n'
           ' xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#"\n xmlns:z="http://www.zotero.org/namespaces/export#"\n'
           ' xmlns:dc="http://purl.org/dc/elements/1.1/"\n xmlns:dcterms="http://purl.org/dc/terms/"\n'
           ' xmlns:bib="http://purl.org/net/biblio#"\n xmlns:foaf="http://xmlns.com/foaf/0.1/"\n'
           ' xmlns:link="http://purl.org/rss/1.0/modules/link/"\n xmlns:prism="http://prismstandard.org/namespaces/1.2/basic/">\n']
    tree: dict = {}          # 分类树：名字 -> 子树；子树里 "\0" 放论文的 rdf 地址
    tree["\0"] = []
    for n, p in enumerate(papers, 1):
        m, it = p.meta, f"#item_{n}"
        t = item_type(m)
        title = m.get("title_en") or m.get("title_zh") or (p.pdf.stem if p.pdf else p.id)
        body = _f("z:itemType", t) + _f("dc:title", title) + _f("dc:date", _date(m)) + _f("dcterms:abstract", m.get("abstract"))
        names = _authors(m.get("authors", ""))
        if names:
            body += "    <bib:authors><rdf:Seq>\n" + "".join(_person(a) for a in names) + "    </rdf:Seq></bib:authors>\n"
        venue = (m.get("venue") or "").strip()
        arxiv = _arxiv(m.get("arxiv", ""))
        if t == "preprint":
            body += _f("dc:publisher", venue or ("arXiv" if arxiv else ""))
        elif t not in ("webpage",):
            body += _f("prism:publicationName", venue)
        if _doi(m.get("doi", "")):
            body += _f("dc:identifier", "DOI " + re.sub(r"^(https?://(dx\.)?doi\.org/|doi:\s*)", "", m["doi"].strip(), flags=re.I))
        url = m.get("url") or (f"https://arxiv.org/abs/{arxiv}" if arxiv else "")
        if url:
            body += f"    <dc:identifier><dcterms:URI><rdf:value>{_x(url)}</rdf:value></dcterms:URI></dc:identifier>\n"
        extra = [f"arXiv: {arxiv}"] if arxiv else []
        if m.get("title_zh") and m.get("title_en"):
            extra.append(f"titleTranslation: {m['title_zh']}")
        body += _f("dc:description", "\n".join(extra))
        body += "".join(_f("dc:subject", lb) for lb in p.labels)
        res = resource(n, p) if p.pdf else None
        if res:
            body += f'    <link:link rdf:resource="{it}_pdf"/>\n'
        if p.note.strip():
            body += f'    <dcterms:isReferencedBy rdf:resource="{it}_note"/>\n'
        out.append(f'  <bib:Document rdf:about="{it}">\n{body}  </bib:Document>\n')
        if res:
            out.append(f'  <z:Attachment rdf:about="{it}_pdf">\n    <z:itemType>attachment</z:itemType>\n'
                       f'    <rdf:resource rdf:resource="{_x(res)}"/>\n{_f("dc:title", "PDF")}'
                       '    <link:type>application/pdf</link:type>\n  </z:Attachment>\n')
        if p.note.strip():
            out.append(f'  <bib:Memo rdf:about="{it}_note">\n    <rdf:value>{_x("<h1>" + _x(tr("论文笔记")) + "</h1>" + _note_html(p.note))}</rdf:value>\n  </bib:Memo>\n')
        for path in p.cats or [""]:
            node = tree
            for seg in [s for s in path.split("/") if s.strip()]:
                node = node.setdefault(seg.strip(), {"\0": []})
            node["\0"].append(it)

    counter = [0]

    def coll(name: str, node: dict) -> str:
        """写出这个分类和它下面的所有子分类，返回它自己的 rdf 地址。"""
        counter[0] += 1
        me = f"#collection_{counter[0]}"
        kids = [coll(k, v) for k, v in node.items() if k != "\0"]
        body = _f("dc:title", name) + "".join(f'    <dcterms:hasPart rdf:resource="{i}"/>\n' for i in [*dict.fromkeys(node["\0"]), *kids])
        out.append(f'  <z:Collection rdf:about="{me}">\n{body}  </z:Collection>\n')
        return me

    coll(root_name, tree)
    out.append("</rdf:RDF>\n")
    return "".join(out)


def root_name() -> str:
    return tr("Yomiori 导入 {day}", day=date.today().isoformat())


# ---------- 和 Zotero 说话 ----------
def running(timeout: float = 2.0) -> bool:
    try:
        with urllib.request.urlopen(HOST + "/connector/ping", timeout=timeout) as r:
            return r.status == 200
    except (urllib.error.URLError, OSError, ValueError):
        return False


def send(xml: str, timeout: float = 3600) -> int:
    """交给 Zotero 导入，返回它建了几条顶层条目。大库 PDF 多，Zotero 复制文件要一会儿，所以等得久。"""
    req = urllib.request.Request(
        f"{HOST}/connector/import?session={uuid.uuid4().hex}", data=xml.encode("utf-8"), method="POST",
        headers={"Content-Type": "application/rdf+xml; charset=utf-8", "User-Agent": "Yomiori"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            body = r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", "replace")[:300]
        if e.code == 500 and "libraryEditable" in detail:
            raise ValueError(tr("Zotero 当前选中的文献库是只读的，请在 Zotero 左侧选“我的文库”再试")) from None
        raise ValueError(tr("Zotero 拒绝了导入（{code}）：{detail}", code=e.code, detail=detail or e.reason)) from None
    except (urllib.error.URLError, OSError) as e:
        raise ValueError(tr("连不上 Zotero：{msg}。请先打开 Zotero 再试", msg=getattr(e, "reason", e))) from None
    try:
        return len(json.loads(body or "[]"))
    except ValueError:
        return 0


# ---------- 后台任务 ----------
class Push:
    """推送在后台线程做（大库要几分钟），页面轮询 status。"""

    def __init__(self, app):
        self.app = app
        self.lock = threading.Lock()
        self.status: dict = {"state": "idle"}

    def busy(self) -> bool:
        return self.status.get("state") == "running"

    def info(self) -> dict:
        return {**self.status, "zotero_running": running(1.0), "zotero_data": [c["path"] for c in locate.candidates()]}

    def plan(self, ids: list[str] | None, skip_existing: bool) -> tuple[list[Paper], int, int, str]:
        papers = collect(self.app.lib, ids)
        total = len(papers)
        found, where = in_zotero() if skip_existing else (set(), "")
        if found:
            papers = [p for p in papers if not (keys(p.meta) & found)]
        return papers, total, total - len(papers), where

    def start(self, ids: list[str] | None = None, skip_existing: bool = True) -> dict:
        with self.lock:
            if self.busy():
                return self.status
            if not running():
                raise ValueError(tr("没检测到正在运行的 Zotero。请先打开 Zotero 桌面版（6 或 7），或改用“导出成文件夹”"))
            self.status = {"state": "running", "phase": tr("正在整理文献库…"), "mode": "zotero"}
        threading.Thread(target=self._run, args=(ids, skip_existing), daemon=True, name="zotero-push").start()
        return self.status

    def _run(self, ids, skip_existing):
        try:
            papers, total, skipped, _ = self.plan(ids, skip_existing)
            pdfs = sum(1 for p in papers if p.pdf)
            if not papers:
                self.status = {"state": "done", "mode": "zotero", "sent": 0, "pdfs": 0, "skipped": skipped, "total": total,
                               "message": tr("全部 {n} 篇都已经在 Zotero 里了", n=total)}
                return
            self.status = {"state": "running", "mode": "zotero", "total": total, "skipped": skipped, "sending": len(papers), "pdfs": pdfs,
                           "phase": tr("Zotero 正在导入 {n} 篇（{p} 个 PDF），PDF 多时要几分钟，请不要关掉 Zotero…", n=len(papers), p=pdfs)}
            name = root_name()
            made = send(rdf(papers, lambda n, p: p.pdf.resolve().as_uri(), name))
            log.info("推送到 Zotero：%d 篇（%d 个 PDF），跳过已有 %d 篇，Zotero 回报 %d 条", len(papers), pdfs, skipped, made)
            self.status = {"state": "done", "mode": "zotero", "sent": len(papers), "pdfs": pdfs, "skipped": skipped, "total": total,
                           "collection": name, "missing": [p.id for p in papers if p.missing]}
        except Exception as e:  # noqa: BLE001
            log.exception("推送到 Zotero 失败")
            self.status = {"state": "error", "mode": "zotero", "error": str(e)}

    def package(self, dest: str, ids: list[str] | None = None) -> dict:
        """Zotero 没开时：导出成文件夹（.rdf + files/），PDF 是复制的。"""
        if self.busy():
            raise ValueError(tr("正在推送到 Zotero，请等它做完"))
        base = Path(dest).expanduser()
        if not base.is_dir():
            raise ValueError(tr("文件夹不存在：{path}", path=str(base)))
        folder = base / f"Yomiori-Zotero-{date.today().isoformat()}"
        n = 1
        while folder.exists():
            n += 1
            folder = base / f"Yomiori-Zotero-{date.today().isoformat()}-{n}"
        papers = collect(self.app.lib, ids)
        files = folder / "files"
        files.mkdir(parents=True)

        def copy(i: int, p: Paper) -> str | None:
            safe = re.sub(r'[\\/:*?"<>|\x00-\x1f]+', "_", (p.meta.get("title_en") or p.id))[:80].strip(" ._") or p.id
            target = files / str(i) / f"{safe}.pdf"
            target.parent.mkdir()
            try:
                shutil.copyfile(p.pdf, target)
            except OSError as e:
                p.missing = str(e)
                return None
            return f"files/{i}/{target.name}"

        (folder / "Yomiori.rdf").write_text(rdf(papers, copy, root_name()), encoding="utf-8")
        return {"path": str(folder), "rdf": str(folder / "Yomiori.rdf"), "papers": len(papers),
                "pdfs": sum(1 for p in papers if p.pdf and not p.missing)}
