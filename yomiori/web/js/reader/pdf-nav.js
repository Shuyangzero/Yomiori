/* 直接读 PDF 的论文：PDF 自带的书签做目录；页上的链接能点（引用跳到参考文献那页的那一处，网址在新标签页打开），
   悬停能先看一眼要跳去的地方；AI 回答里的“图 2”“表 3”“第 2.1 节”能跳到那一页。
   数据来自 /api/p/ID/pdf-nav（服务器读一次 PDF 后缓存），一篇只取一次。 */
(function (PR) {
  "use strict";
  const PAGE_SEL = "#paper .orig-page .pdf-page-surface";
  const enabled = () => !!PR.pdfMain?.() && PR.store?.mode === "server";
  let nav = null, loading = null, loadedFor = null;

  function load() {
    if (!enabled()) return Promise.resolve(null);
    if (loading && loadedFor === PR.pid) return loading;
    loadedFor = PR.pid;
    loading = fetch("/api/p/" + encodeURIComponent(PR.pid) + "/pdf-nav")
      .then((r) => (r.ok ? r.json() : null)).catch(() => null)
      .then((d) => {
        nav = { outline: d?.outline || [], links: d?.links || {}, figures: d?.figures || {}, sections: d?.sections || {} };
        index(); draw();
        if (document.body.classList.contains("drawer-open") && PR.$(".drawer-body.toc")) PR.renderDrawer?.();
        PR.chatRefresh?.();
        return nav;
      });
    return loading;
  }

  /* AI 回答里的 [图 2](#fig:2)：跳到图所在的原页 */
  function index() {
    if (!nav || !PR.xindex || !enabled()) return;
    for (const kind of ["fig", "tab"]) for (const [key, page] of Object.entries(nav.figures[kind] || {})) PR.xindex[kind][key] ??= "orig-" + page;
    for (const [key, [page]] of Object.entries(nav.sections || {})) PR.xindex.sec[key] ??= "orig-" + page;
  }

  /* ---------- 目录 ---------- */
  function tocHtml() {
    if (!nav) { load(); return '<p class="hint">' + PR.t("加载中…") + "</p>"; }
    const pages = (PR.state.paper.meta || {}).pages || [];
    const now = PR.pdfCurrentPage ? PR.pdfCurrentPage() : 0;
    let current = -1;
    nav.outline.forEach((m, i) => { if (m.page <= now) current = i; });
    let html = '<nav class="toc outline">';
    html += nav.outline.map((m, i) => '<a href="#orig-' + m.page + '" data-go-orig="' + m.page + '" data-top="' + m.top + '" class="l' + Math.min(6, m.level + 1) + '"' +
      (i === current ? ' aria-current="location"' : "") + '><span class="outline-title">' + PR.esc(m.title) + '</span><span class="cnt">' + m.page + "</span></a>").join("");
    if (!nav.outline.length) html += '<p class="hint">' + PR.t("这份 PDF 没有自带书签目录。") + "</p>";
    html += '<div class="group">' + PR.t("页面") + "</div>" + pages.map((p, i) => {
      const n = p.n || i + 1;
      return '<a href="#orig-' + n + '" data-go-orig="' + n + '" class="l1"' + (n === now && !nav.outline.length ? ' aria-current="location"' : "") + ">" + PR.t("第 {n} 页", { n }) + "</a>";
    }).join("");
    return html + "</nav>";
  }

  /* ---------- 跳到页上的某一处 ---------- */
  function jump(page, top, origin) {
    const fig = document.getElementById("orig-" + page);
    if (!fig) return false;
    if (!(top > 0.02)) { PR.jumpTo("orig-" + page, { origin, noFlash: true }); return true; }
    const surface = fig.querySelector(".pdf-page-surface") || fig;
    let mark = document.getElementById("pdf-at");
    if (!mark) { mark = document.createElement("i"); mark.id = "pdf-at"; mark.className = "pdf-at"; mark.setAttribute("aria-hidden", "true"); }
    mark.style.top = (top * 100).toFixed(2) + "%";
    surface.append(mark);
    PR.jumpTo("pdf-at", { origin, noFlash: true });
    mark.classList.remove("flash"); void mark.offsetWidth; mark.classList.add("flash");
    history.replaceState(history.state, "", "#orig-" + page);
    return true;
  }

  /* ---------- 页上的链接 ---------- */
  const pageNum = (node) => Number((node.closest(".orig-page")?.id || "").slice(5)) || 0;
  function draw() {
    if (!nav || !enabled()) return;
    for (const node of PR.$$(PAGE_SEL)) {
      const list = nav.links[String(pageNum(node))] || [];
      let layer = node.querySelector(":scope > .pdf-link-layer");
      if (!list.length) { layer?.remove(); continue; }
      if (layer) continue;
      layer = document.createElement("div"); layer.className = "pdf-link-layer"; layer.setAttribute("aria-hidden", "true");
      layer.innerHTML = list.map(({ rect: [l, t, w, h] }, i) => '<i class="pdf-link" data-link="' + i + '" style="left:' + l * 100 + "%;top:" + t * 100 + "%;width:" + w * 100 + "%;height:" + h * 100 + '%"></i>').join("");
      node.append(layer);
    }
  }
  function linkAt(node, e) {
    const list = nav && nav.links[String(pageNum(node))];
    if (!list) return null;
    const r = node.getBoundingClientRect(), x = (e.clientX - r.left) / r.width, y = (e.clientY - r.top) / r.height;
    const i = list.findIndex(({ rect: [l, t, w, h] }) => x >= l && x <= l + w && y >= t && y <= t + h);
    return i < 0 ? null : { link: list[i], el: node.querySelector('.pdf-link[data-link="' + i + '"]') || node };
  }
  // 划线的点击处理先注册（pdf-notes.js），点在划线上时它先处理
  document.addEventListener("click", (e) => {
    if (!nav || e.button !== 0 || document.body.classList.contains("pv-snipping")) return;
    const node = e.target.closest?.(PAGE_SEL);
    const sel = getSelection();
    if (!node || (sel && !sel.isCollapsed)) return;
    const hit = linkAt(node, e);
    if (!hit) return;
    e.preventDefault(); e.stopImmediatePropagation();
    PR.hidePopover?.();
    if (hit.link.url) window.open(hit.link.url, "_blank", "noopener,noreferrer");
    else jump(hit.link.page, hit.link.top, hit.el);
  }, true);

  /* 悬停：网址显示地址；页内链接显示目标处的一小块原页 */
  let hot = null, hoverT = null;
  function preview(link) {
    if (link.url) return '<div class="hd">' + PR.t("打开网址") + '</div><div class="cap pdf-link-url">' + PR.esc(link.url) + "</div>";
    const p = ((PR.state.paper.meta || {}).pages || []).find((x, i) => (x.n || i + 1) === link.page);
    const head = '<div class="hd">' + PR.t("跳到第 {page} 页", { page: link.page }) + "</div>";
    if (!p || !p.img) return head;
    const w = Number(p.w) || 612, h = Number(p.h) || 792, x0 = 0.06, bw = 0.88, y0 = Math.max(0, Math.min(0.84, (link.top || 0) - 0.01)), bh = 0.16;
    return head + '<div class="pdf-peek" style="aspect-ratio:' + (bw * w).toFixed(1) + " / " + (bh * h).toFixed(1) + '"><img alt="" src="' + PR.esc(PR.imageUrl(p.img)) +
      '" style="width:' + (100 / bw).toFixed(3) + "%;left:" + (-x0 / bw * 100).toFixed(3) + "%;top:" + (-y0 / bh * 100).toFixed(3) + '%"></div>';
  }
  document.addEventListener("mousemove", PR.debounce((e) => {
    if (!nav) return;
    const node = e.target.closest?.(PAGE_SEL);
    const hit = node && !document.body.classList.contains("pv-snipping") ? linkAt(node, e) : null;
    node?.classList.toggle("on-pdf-link", !!hit);
    const el = hit && hit.el;
    if (el === hot) return;
    hot?.classList.remove("hot"); hot = el || null; clearTimeout(hoverT);
    if (!hit) { PR.hidePopoverSoon?.(); return; }
    el.classList.add("hot");
    hoverT = setTimeout(() => { if (hot === el && getSelection().isCollapsed) PR.popover(el, preview(hit.link)); }, 250);
  }, 20), { passive: true });

  const refresh = PR.debounce(() => { if (!enabled()) return; load(); index(); draw(); }, 50);
  ["rendered", "reader", "dock", "pages-rendered"].forEach((ev) => PR.on(ev, refresh));
  new MutationObserver((records) => {
    if (nav && records.some((r) => [...r.addedNodes].some((x) => x.nodeType === 1 && (x.matches?.(".pdf-page-surface, .orig-page") || x.querySelector?.(".pdf-page-surface"))))) refresh();
  }).observe(document.body, { childList: true, subtree: true });

  PR.pdfNav = { load, tocHtml, jump, index, draw, data: () => nav, preview };
})(window.PR);
