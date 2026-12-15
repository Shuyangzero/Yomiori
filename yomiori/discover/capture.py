"""取文浏览器：用本机的 Chrome / Edge 开一个 Yomiori 专用窗口（独立配置目录，登录状态留在数据目录里），
在里面打开 DOI、登录学校或出版社账号、点开 PDF，PDF 一加载出来就自动放进文献库，元数据自动补全。
打开的是一篇论文时，页面里有出版社标的全文链接（citation_pdf_url 或常见的“查看 PDF”链接）就自动点过去；
从文献库的“待补全文”条目打开时，截到的 PDF 直接补进那一条（attach_pdf），不另建条目。

做法：DevTools 协议在每个页面（含弹出的新标签页、跨域 iframe）上拦截“文档”类请求的响应头，
是 PDF 就取出正文原样回填给页面（页面照常显示），同时在后台入库。用户的日常浏览器和登录信息不受影响。
"""
from __future__ import annotations

import base64
import json
import re
import subprocess
import threading
import time
import urllib.request
from pathlib import Path

from ..app import config
from ..app.i18n import tr
from ..app.log import log
from ..library import rules
from ..pdf import sources
from . import adder
from .cdp import CDP, Closed

PDF_TYPES = ("application/pdf", "application/x-pdf")
LOOSE_TYPES = ("application/octet-stream", "binary/octet-stream", "application/download", "application/x-download",
               "application/force-download", "application/unknown")


def _header(headers: list[dict], name: str) -> str:
    name = name.lower()
    return next((h.get("value", "") for h in headers or [] if h.get("name", "").lower() == name), "")


def _looks_pdf(url: str, headers: list[dict]) -> bool:
    ctype = _header(headers, "content-type").lower()
    if any(t in ctype for t in PDF_TYPES):
        return True
    disposition = _header(headers, "content-disposition").lower()
    if any(t in ctype for t in LOOSE_TYPES) or not ctype or "attachment" in disposition:
        # 出版社常把 PDF 当附件下载（octet-stream、链接以 /pdf 结尾）；先取下来，再看文件头是不是 %PDF
        size = _header(headers, "content-length")
        return not size.isdigit() or int(size) <= 200 * 1024 * 1024
    return False


def _first_page_text(data: bytes) -> str:
    try:
        import pypdfium2 as pdfium
        pdf = pdfium.PdfDocument(data)
        return pdf[0].get_textpage().get_text_range()[:8000] if len(pdf) else ""
    except Exception:  # noqa: BLE001
        return ""


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", (s or "").lower())


def matches(rec: dict, text: str) -> bool:
    """截到的 PDF 是不是打开的那篇：第一页有它的 DOI 或题名就算；第一页一个 DOI 都没有也算（只能信这个标签页）。"""
    if not rec:
        return False
    low = text.lower()
    if rec.get("doi") and rec["doi"].lower() in low:
        return True
    title = _norm(rec.get("title", ""))
    if len(title) > 20 and title[:60] in _norm(text):
        return True
    return not sources.DOI_RE.search(text)


# 论文页上的全文链接：出版社给 Google Scholar 标的 citation_pdf_url，其次是几家大出版社正文 PDF 的固定路径
# （ScienceDirect 的 pdfft、Wiley / T&F / ACM / SAGE 的 /doi/pdf、Springer 的 /content/pdf、IEEE 的 stamp.jsp）。
# 不认随便一个 .pdf 链接：补充材料、参考文献的 PDF 也长那样。页面本身已经是 PDF 时什么都不返回。
PDF_LINKS_JS = r"""(() => {
  if (document.contentType === "application/pdf") return [];
  const abs = (u) => { try { return new URL(u, location.href).href; } catch (e) { return ""; } };
  const out = [...document.querySelectorAll('meta[name="citation_pdf_url"]')].map(m => abs(m.content));
  const main = /\/pdfft(\?|$)|\/doi\/(pdf|epdf|pdfdirect)\/|\/content\/pdf\/|\/stamp\/stamp\.jsp/i;
  for (const a of document.querySelectorAll("a[href]")) {
    if (main.test(a.getAttribute("href") || "")) out.push(abs(a.getAttribute("href")));
  }
  return [...new Set(out.filter(u => /^https?:/i.test(u)))].slice(0, 8);
})()"""
FOLLOW_SECONDS = 300  # 留时间给用户登录学校账号、过出版社的人机验证（这些都由用户自己在窗口里完成）


# 只接管网页和跨域 iframe；连浏览器自己的界面、扩展的后台页也一起挂起等调试器会卡住 setAutoAttach
ATTACH = {"autoAttach": True, "waitForDebuggerOnStart": True, "flatten": True,
          "filter": [{"type": "page", "exclude": False}, {"type": "iframe", "exclude": False}, {"exclude": True}]}


class Capture:
    def __init__(self, app, on_added=None):
        self.app = app
        self.on_added = on_added  # (key, pid) → 每日更新里那条“待取全文”就划掉
        self.profile = config.HOME / "capture-browser"
        self.lock = threading.RLock()         # 只护下面这些表；读 CDP 回包的线程也要拿它，所以等回包时绝不能拿着
        self.launch_lock = threading.Lock()   # 启动 / 连接浏览器
        self.cdp: CDP | None = None
        self.proc = None
        self.sessions: dict[str, str] = {}   # sessionId → targetId
        self.parent: dict[str, str] = {}     # targetId → 打开它的标签页 / 所在页面
        self.pending: dict[str, dict] = {}   # targetId → 从“发现”页打开的那条记录
        self.seen: dict[str, float] = {}     # 同一个请求不重复入库
        self.ready: set[str] = set()         # 已开好拦截的 sessionId
        self.recent: list[dict] = []

    # ---------- 浏览器 ----------
    def _port(self) -> int | None:
        try:
            port = int((self.profile / "DevToolsActivePort").read_text().split()[0])
            urllib.request.urlopen(f"http://127.0.0.1:{port}/json/version", timeout=2).read()
            return port
        except (OSError, ValueError, IndexError):
            return None

    def _launch(self) -> int:
        from ..weblog.snapshot import browser_path
        browser = browser_path()
        if not browser:
            raise ValueError(tr("没找到 Chrome 或 Edge，取文浏览器需要其中一个"))
        self.profile.mkdir(parents=True, exist_ok=True)
        (self.profile / "DevToolsActivePort").unlink(missing_ok=True)
        self.proc = subprocess.Popen([browser, f"--user-data-dir={self.profile}", "--remote-debugging-port=0",
                                      f"--disk-cache-dir={self.profile / 'cache'}", "--no-first-run",
                                      "--no-default-browser-check", "about:blank"],
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(150):
            port = self._port()
            if port:
                return port
            time.sleep(0.1)
        raise ValueError(tr("取文浏览器没有启动成功"))

    def ensure(self):
        with self.launch_lock:
            if self.cdp and not self.cdp.closed.is_set():
                return self.cdp
            port = self._port() or self._launch()
            info = json.loads(urllib.request.urlopen(f"http://127.0.0.1:{port}/json/version", timeout=5).read())
            with self.lock:
                self.sessions.clear()
            self.cdp = CDP(info["webSocketDebuggerUrl"], self._event)
            downloads = self.profile / "downloads"  # 附件式下载也留在 E 盘的数据目录，不进 C 盘的“下载”
            downloads.mkdir(parents=True, exist_ok=True)
            try:
                self.cdp.send("Browser.setDownloadBehavior", {"behavior": "allow", "downloadPath": str(downloads)})
            except RuntimeError:
                pass
            self.cdp.send("Target.setDiscoverTargets", {"discover": True})
            self.cdp.send("Target.setAutoAttach", ATTACH)
            return self.cdp

    def open(self, url: str, rec: dict | None = None, *, tags=(), labels=(), origin: str = "", key: str = "",
             attach: str = "") -> dict:
        """先开空白标签页、等拦截开好再跳转：createTarget 直接带地址时，首个请求会在拦截生效前发出去。
        attach：文献库里一条只有网页的条目；截到这篇的 PDF 就补进它。"""
        cdp = self.ensure()
        target = cdp.send("Target.createTarget", {"url": "about:blank"})["targetId"]
        if rec is not None or tags or key or attach:
            with self.lock:
                self.pending[target] = {"rec": rec or {}, "tags": list(tags), "labels": list(labels),
                                        "origin": origin, "key": key, "url": url, "opened": time.time(), "attach": attach}
        session = ""
        for _ in range(50):
            with self.lock:
                session = next((s for s, t in self.sessions.items() if t == target and s in self.ready), "")
            if session:
                break
            time.sleep(0.1)
        if url and url != "about:blank":
            if session:
                cdp.send("Page.navigate", {"url": url}, session, wait=None)  # 慢站点（学校代理、出版社）别卡住接口
                if rec:
                    threading.Thread(target=self._follow_pdf, args=(session, target), daemon=True).start()
            else:  # 拦截没开好也照样打开，至少页面能用
                log.warning("取文浏览器：标签页 %s 未就绪，直接打开", target)
                cdp.send("Target.closeTarget", {"targetId": target})
                target = cdp.send("Target.createTarget", {"url": url})["targetId"]
        try:
            cdp.send("Target.activateTarget", {"targetId": target})
        except RuntimeError:
            pass
        return {"ok": True}

    def _follow_pdf(self, session: str, target: str):
        """论文页打开后，找到出版社标的全文链接就跳过去，PDF 一加载就被 _paused 截下。
        截到了（这条不再等）、标签页关了、或超时就停；同一个链接只跳一次，用户在页面里自己点也照常截。"""
        tried: set[str] = set()
        deadline = time.time() + FOLLOW_SECONDS
        while time.time() < deadline:
            time.sleep(1.5)
            with self.lock:
                if target not in self.pending or session not in self.sessions:
                    return
            cdp = self.cdp
            try:
                res = cdp.send("Runtime.evaluate", {"expression": PDF_LINKS_JS, "returnByValue": True}, session, wait=10)
            except (RuntimeError, Closed, OSError):
                continue  # 页面正在跳转，下一轮再看
            links = ((res or {}).get("result") or {}).get("value") or []
            nxt = next((u for u in links if isinstance(u, str) and u not in tried), "")
            if not nxt:
                continue
            tried.add(nxt)
            log.info("取文浏览器：自动打开全文链接 %s", nxt)
            try:
                cdp.send("Page.navigate", {"url": nxt}, session, wait=None)
            except (Closed, OSError):
                return

    def status(self) -> dict:
        with self.lock:
            running = bool(self.cdp and not self.cdp.closed.is_set())
            return {"running": running, "waiting": len(self.pending) if running else 0, "recent": self.recent[-20:][::-1]}

    def close(self):
        if self.cdp:
            self.cdp.close()

    # ---------- 事件 ----------
    def _event(self, msg: dict):
        method, params, session = msg["method"], msg.get("params", {}), msg.get("sessionId")
        if method == "Target.attachedToTarget":
            info = params["targetInfo"]
            with self.lock:
                self.sessions[params["sessionId"]] = info["targetId"]
                owner = self.sessions.get(session) if session else info.get("openerId")
                if owner:
                    self.parent.setdefault(info["targetId"], owner)
            threading.Thread(target=self._attach, args=(params["sessionId"], info), daemon=True).start()
        elif method in ("Target.targetCreated", "Target.targetInfoChanged"):
            info = params["targetInfo"]
            if info.get("openerId"):
                with self.lock:
                    self.parent.setdefault(info["targetId"], info["openerId"])
        elif method == "Target.detachedFromTarget":
            with self.lock:
                self.sessions.pop(params.get("sessionId"), None)
                self.ready.discard(params.get("sessionId"))
        elif method == "Target.targetDestroyed":
            with self.lock:
                self.pending.pop(params["targetId"], None)
                self.parent.pop(params["targetId"], None)
        elif method == "Fetch.requestPaused":
            threading.Thread(target=self._paused, args=(session, params), daemon=True).start()

    def _attach(self, session: str, info: dict):
        cdp = self.cdp
        try:
            if info.get("type") in ("page", "iframe"):
                cdp.send("Fetch.enable", {"patterns": [{"urlPattern": "*", "resourceType": "Document", "requestStage": "Response"}]}, session)
                cdp.send("Target.setAutoAttach", ATTACH, session)
                with self.lock:
                    self.ready.add(session)
            cdp.send("Runtime.runIfWaitingForDebugger", {}, session, wait=None)
        except (RuntimeError, Closed, OSError):
            log.debug("取文浏览器：接管页面失败 %s", info.get("url"), exc_info=True)

    def _paused(self, session: str, p: dict):
        cdp, rid = self.cdp, p["requestId"]
        url = p.get("request", {}).get("url", "")
        headers = p.get("responseHeaders") or []
        status = p.get("responseStatusCode") or 0
        try:
            if not (200 <= status < 300) or not _looks_pdf(url, headers):
                cdp.send("Fetch.continueRequest", {"requestId": rid}, session, wait=None)
                return
            body = cdp.send("Fetch.getResponseBody", {"requestId": rid}, session, wait=180)
            raw = base64.b64decode(body["body"]) if body.get("base64Encoded") else body["body"].encode("latin-1")
            keep = [h for h in headers if h.get("name", "").lower() not in ("content-encoding", "content-length", "transfer-encoding")]
            cdp.send("Fetch.fulfillRequest", {"requestId": rid, "responseCode": status, "responseHeaders": keep,
                                              "body": base64.b64encode(raw).decode()}, session, wait=60)
        except (RuntimeError, Closed, OSError, KeyError, ValueError):
            log.debug("取文浏览器：处理响应失败 %s", url, exc_info=True)
            try:
                cdp.send("Fetch.continueRequest", {"requestId": rid}, session, wait=None)
            except (Closed, OSError):
                pass
            return
        if not raw.startswith(b"%PDF"):
            return
        with self.lock:
            target = self.sessions.get(session, "")
        threading.Thread(target=self._import, args=(raw, target, url), daemon=True).start()

    def _owner(self, target: str) -> tuple[str, dict | None]:
        for attempt in range(3):  # 直链 PDF 可能比 open() 登记这条记录还快，稍等一下再认
            node = target
            with self.lock:
                for _ in range(8):
                    if node in self.pending:
                        return node, self.pending[node]
                    node = self.parent.get(node, "")
                    if not node:
                        break
            time.sleep(0.5)
        return "", None

    def _import(self, data: bytes, target: str, url: str):
        digest = adder.sha(data)
        with self.lock:
            if self.seen.get(digest, 0) > time.time() - 120:
                return
            self.seen[digest] = time.time()
        owner, job = self._owner(target)
        entry = {"time": time.strftime("%H:%M"), "url": url, "state": "adding", "title": "", "id": ""}
        with self.lock:
            self.recent.append(entry)
            del self.recent[:-40]
        text = _first_page_text(data)
        rec = job["rec"] if job and matches(job["rec"], text) else None
        if job and rec is None:
            job = None  # 这份 PDF 是别的论文（参考文献、补充材料），按它自己的 DOI 入库，打开的那条继续等
        if rec is None:
            rec = adder.from_text(text) if text else {}
        if job and job.get("attach"):
            entry["from"] = job["attach"]
        try:
            self.app.location.begin()
            try:
                pid, fresh = None, False
                if job and job.get("attach"):
                    pid, fresh = self._attach_to_item(job["attach"], data, rec)
                if pid is None:
                    pid, fresh = adder.add_pdf(self.app, data, rec, tags=(job or {}).get("tags", ()),
                                               labels=(job or {}).get("labels", ()), origin=(job or {}).get("origin") or "capture")
            finally:
                self.app.location.end()
        except Exception as e:  # noqa: BLE001  入库失败只记在列表里，浏览器照常用
            entry.update(state="error", error=str(e))
            log.exception("取文浏览器：入库失败 %s", url)
            return
        summary = (self.app.lib.ws(pid).load("item") or {}).get("meta_override") or {}
        entry.update(state="added" if fresh else "exists", id=pid, title=summary.get("title_en") or rec.get("title") or url)
        if job:
            with self.lock:
                self.pending.pop(owner, None)
                if job.get("attach"):  # 同一条开了几个标签页：补上了就都不用再等
                    for t in [t for t, j in self.pending.items() if j.get("attach") == job["attach"]]:
                        self.pending.pop(t, None)
            if job.get("key") and self.on_added:
                self.on_added(job["key"], pid)

    def _attach_to_item(self, old: str, data: bytes, rec: dict) -> tuple[str | None, bool]:
        """把截到的 PDF 补进文献库里那条只有网页的条目（分类、标签、星标、题录都带过去，旧条目进回收站）。
        那条已经不在了（删了、别处已补上）就返回 None，照常按 PDF 入库。"""
        lib = self.app.lib
        if not lib.ws(old):
            return None, False
        self.app.jobs.cancel(old)
        name = (rec.get("arxiv") or re.sub(r"[^\w.-]+", "_", rec.get("doi") or "") or "paper") + ".pdf"
        try:
            ws, fresh = lib.attach_pdf(old, data, name)
        except KeyError:
            return None, False
        rules.apply(lib, ws)
        job = ws.load("job") or {}
        if (fresh or not (ws.load("paper") or {}).get("meta", {}).get("pages")) and job.get("state") not in ("queued", "running"):
            self.app.jobs.enqueue(ws, translate_after=False, read=True)
        log.info("取文浏览器：PDF 补进 %s → %s", old, ws.id)
        return ws.id, fresh
