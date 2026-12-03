/* Search rendered original and translated text without rewriting note/Math DOM. */
(function (PR) {
  "use strict";
  const panel = PR.el("section", { class: "reader-nav find-panel", hidden: true, "aria-label": PR.t("搜索") });
  panel.innerHTML = '<input class="input" type="search" aria-label="' + PR.t("搜索原文与译文") + '" placeholder="' + PR.t("搜索原文与译文") + '"><span class="find-count" role="status"></span><button class="btn" data-prev aria-label="' + PR.t("上一个结果") + '">↑</button><button class="btn" data-next aria-label="' + PR.t("下一个结果") + '">↓</button><button class="btn" data-close aria-label="' + PR.t("关闭") + '">×</button>';
  document.body.append(panel);
  const input = panel.querySelector("input"), count = panel.querySelector(".find-count");
  let hits = [], active = -1, returnFocus = null, searching = false;
  // 直接读 PDF 的论文没有正文段落：搜每页抽出的字，命中处画在原页上（pdf-find.js）
  const pdfMode = () => !!PR.pdfFind?.enabled() && !PR.webSearchGroups?.();
  function paint() {
    count.textContent = searching ? PR.t("搜索中…") : hits.length ? (active + 1) + " / " + hits.length : "0 / 0";
    panel.querySelector("[data-prev]").disabled = panel.querySelector("[data-next]").disabled = !hits.length;
    if (pdfMode()) { PR.pdfFind.paint(hits, active); return; }
    for (const win of [window, PR.webContentWindow?.()].filter(Boolean)) {
      if (!win.CSS?.highlights || !win.Highlight) continue;
      const own = hit => hit.range.startContainer.ownerDocument === win.document;
      win.CSS.highlights.set("reader-find", new win.Highlight(...hits.filter(own).map(h => h.range)));
      win.CSS.highlights.set("reader-find-active", new win.Highlight(...(hits[active] && own(hits[active]) ? [hits[active].range] : [])));
    }
  }
  async function searchPdf() {
    searching = !!input.value.trim(); hits = []; active = -1; paint();
    const found = await PR.pdfFind.search(input.value);
    if (!found) return false;  // 被更新的输入取代了
    searching = false; hits = found; paint();
    return true;
  }
  function search() {
    if (pdfMode()) return searchPdf();
    hits = []; active = -1;
    const query = input.value.trim().toLowerCase();
    if (query) {
      // Each block is searched as one stream, so queries can span inline formatting.
      const groups = PR.webSearchGroups?.() || PR.$$("#paper > .blk, #paper > .paper-head").map(block => ({ block, roots: [block] }));
      for (const { block, roots, domId } of groups) {
        const nodes = [];
        let text = "";
        for (const root of roots) {
          const walker = (root.ownerDocument || document).createTreeWalker(root, NodeFilter.SHOW_TEXT, {
          acceptNode: (n) => n.parentElement.closest("button, .katex-mathml, .stale-tag, .inline-notes, script, style") ? NodeFilter.FILTER_REJECT : NodeFilter.FILTER_ACCEPT,
        });
          for (let node; (node = walker.nextNode());) { nodes.push({ node, start: text.length }); text += node.data; }
        }
        const lower = text.toLowerCase();
        for (let pos = lower.indexOf(query); pos >= 0; pos = lower.indexOf(query, pos + query.length)) {
          const first = nodes.find((n) => n.start + n.node.length > pos);
          const last = nodes.find((n) => n.start + n.node.length >= pos + query.length);
          if (!first || !last) continue;
          const range = (first.node.ownerDocument || document).createRange();
          range.setStart(first.node, pos - first.start); range.setEnd(last.node, pos + query.length - last.start);
          hits.push({ range, block, domId });
        }
      }
    }
    paint();
  }
  function move(step) {
    if (!hits.length) return;
    active = active < 0 ? (step < 0 ? hits.length - 1 : 0) : (active + step + hits.length) % hits.length;
    let hit = hits[active];
    if (pdfMode()) { paint(); PR.pdfFind.jump(hit, active); return; }
    if (!hit.range.getClientRects().length && PR.readingView() !== "both") {
      const index = active;
      PR.setView("both");
      if (PR.webSearchGroups?.()) {
        search(); active = Math.min(index, hits.length - 1); hit = hits[active];
        if (!hit) return;
      }
    }
    PR.$$("#paper .flash").forEach((el) => el.classList.remove("flash"));
    PR.jumpTo(hit.domId || hit.block.id, { noFlash: true, instant: true });
    paint();
  }
  function close() {
    panel.hidden = true;
    if (pdfMode()) { searching = false; hits = []; active = -1; PR.pdfFind.clear(); }
    for (const win of [window, PR.webContentWindow?.()].filter(Boolean)) {
      if (win.CSS?.highlights) { win.CSS.highlights.delete("reader-find"); win.CSS.highlights.delete("reader-find-active"); }
    }
    if (returnFocus?.isConnected) returnFocus.focus();
    else input.blur();
  }
  function open() {
    PR.finishPaperChunks?.();
    if (panel.hidden) returnFocus = document.activeElement;
    panel.hidden = false; search(); input.focus(); input.select();
  }
  input.oninput = () => { const r = search(); if (r && r.then) r.then((ok) => ok && move(1)); else move(1); };
  panel.querySelector("[data-prev]").onclick = () => move(-1);
  panel.querySelector("[data-next]").onclick = () => move(1);
  panel.querySelector("[data-close]").onclick = close;
  document.addEventListener("keydown", (e) => {
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "f" && !document.querySelector(".dialog-backdrop.open")) { e.preventDefault(); open(); }
    else if (!panel.hidden && (e.key === "Escape" || (e.key === "Enter" && panel.contains(e.target)))) {
      e.preventDefault(); e.stopImmediatePropagation();
      if (e.key === "Escape") close(); else move(e.shiftKey ? -1 : 1);
    }
  }, true);
  PR.on("rendered", () => { if (!panel.hidden) pdfMode() ? paint() : search(); });
  PR.on("block-rendered", () => { if (!panel.hidden) search(); });
})(window.PR);
