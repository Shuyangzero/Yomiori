/* 原版 PDF 页上的划线和笔记（WhalePaper 的做法）：记下页码、选中的原话和这几行在页面上的位置
   （相对页面宽高的 0–1 坐标），画在原页上面的一层；点划线可以换色、写笔记、提问、问 AI、删除。
   存成普通笔记（reader.json 的 note），只是多一个 pdf: {page, rects}，没有段落锚点也能用。 */
(function (PR) {
  "use strict";
  const S = PR.state;
  const PAGE_SEL = "#pageview .pv-page, #paper .orig-page .pdf-page-surface";
  const MAX_RECTS = 120;
  const pageNum = (node) => node.dataset.n ? Number(node.dataset.n) : Number(node.closest(".orig-page")?.id.slice(5));
  const pdfNotes = () => PR.myNotes().filter((n) => n.pdf && n.pdf.page && Array.isArray(n.pdf.rects) && !n.unmarked);
  const round = (v) => Math.round(v * 10000) / 10000;

  /* 选区在这一页上占的几行：逐个文字块取位置（文字层里块之间的换行不算），同一行相邻的并成一个 */
  PR.pdfSelectionRects = function (range, node) {
    const layer = node.querySelector(".pdf-text-content");
    const pr = node.getBoundingClientRect();
    if (!layer || !pr.width || !pr.height) return [];
    const boxes = [];
    for (const span of layer.querySelectorAll("span")) {
      if (!range.intersectsNode(span)) continue;
      const r = document.createRange();
      r.selectNodeContents(span);
      if (span.contains(range.startContainer)) r.setStart(range.startContainer, range.startOffset);
      if (span.contains(range.endContainer)) r.setEnd(range.endContainer, range.endOffset);
      for (const b of r.getClientRects()) if (b.width > .5 && b.height > .5) boxes.push([b.left, b.top, b.right, b.bottom]);
    }
    boxes.sort((a, b) => a[1] - b[1] || a[0] - b[0]);
    const lines = [];
    for (const b of boxes) {
      const h = b[3] - b[1];
      const line = lines.find((l) => Math.abs((l[1] + l[3]) / 2 - (b[1] + b[3]) / 2) < Math.min(h, l[3] - l[1]) * .5 && b[0] - l[2] < h * 2 && l[0] - b[2] < h * 2);
      if (line) { line[0] = Math.min(line[0], b[0]); line[1] = Math.min(line[1], b[1]); line[2] = Math.max(line[2], b[2]); line[3] = Math.max(line[3], b[3]); }
      else lines.push(b.slice());
    }
    return lines.slice(0, MAX_RECTS).map(([l, t, r, b]) => [
      round((l - pr.left) / pr.width), round((t - pr.top) / pr.height), round((r - l) / pr.width), round((b - t) / pr.height)]);
  };

  /* 选中的文字：有的 PDF 不带空格字符，文字层里词挨着词。按字块间距补空格、换行处补空格 */
  PR.pdfSelectionText = function (range, node) {
    const layer = node && node.querySelector(".pdf-text-content");
    if (!layer) return null;
    let out = "", prev = null;
    for (const span of layer.querySelectorAll("span")) {
      if (!range.intersectsNode(span)) continue;
      let text = span.textContent;
      if (span.contains(range.endContainer)) text = text.slice(0, range.endOffset);
      if (span.contains(range.startContainer)) text = text.slice(range.startContainer === span.firstChild ? range.startOffset : 0);
      if (!text) continue;
      const box = { l: parseFloat(span.style.left), t: parseFloat(span.style.top), h: parseFloat(span.style.height) || 1, w: span.getBoundingClientRect().width };
      if (prev) {
        const sameLine = Math.abs(box.t - prev.t) < Math.min(box.h, prev.h) * .5;
        const gap = box.l - prev.right;
        if ((!sameLine || gap > Math.min(box.h, prev.h) * .18) && !/\s$/.test(out) && !/^\s/.test(text)) {
          out = !sameLine && /-$/.test(out) ? out.slice(0, -1) : out + " ";
        }
      }
      out += text;
      const scale = layer.getBoundingClientRect().width / (layer.offsetWidth || 1);
      prev = { t: box.t, h: box.h, right: box.l + box.w / (scale || 1) };
    }
    return out.replace(/\s+/g, " ").trim();
  };

  /* 从 PDF 选区记一条：kind 是 highlight / note / question */
  PR.addPdfNote = function (sel, kind, color) {
    if (!sel || !sel.rects || !sel.rects.length) return null;
    color = color || (PR.prefs.penColors || {}).marker || "yellow";
    const note = { id: PR.uid("n"), kind, color, quote: sel.text, body: "", created: PR.nowIso(), pdf: { page: sel.page, rects: sel.rects } };
    if (sel.anchor) note.anchor = sel.anchor;
    if (kind === "highlight") {
      PR.saveNote(note);
      if (PR.prefs.penColors?.marker !== color) { PR.prefs.penColors = { ...PR.prefs.penColors, marker: color }; PR.persistReaderPrefs?.(); }
      PR.toast(PR.t("已划线　点划线可以写笔记或改颜色"), { label: PR.t("撤销"), fn: () => PR.undoAnnotation(note.id) }, 2600);
    } else {
      PR.saveNote(note);
      PR.editPdfNote(note.id);
    }
    return note;
  };

  /* 原页没有段落可贴边注：笔记都在右侧笔记面板里写 */
  PR.editPdfNote = function (id) {
    if (!PR.notesPanelOpen()) PR.openSide("notes");
    PR.renderNotesPanel(id);
  };

  /* ---------- 画在原页上 ---------- */
  function draw() {
    const byPage = new Map();
    for (const n of pdfNotes()) (byPage.get(n.pdf.page) || byPage.set(n.pdf.page, []).get(n.pdf.page)).push(n);
    for (const node of PR.$$(PAGE_SEL)) {
      const list = byPage.get(pageNum(node)) || [];
      let layer = node.querySelector(":scope > .pdf-note-layer");
      if (!list.length) { layer?.remove(); continue; }
      if (!layer) { layer = document.createElement("div"); layer.className = "pdf-note-layer"; layer.setAttribute("aria-hidden", "true"); node.append(layer); }
      const html = list.map((n) => n.pdf.rects.map(([l, t, w, h], i) =>
        '<i class="pdf-hl c-' + PR.esc(n.color || "yellow") + (n.style === "underline" ? " ul" : "") + (n.kind === "question" ? " q" : "") + (n.kind !== "highlight" && i === 0 ? " has-note" : "") +
        '" data-note="' + PR.esc(n.id) + '" style="left:' + l * 100 + "%;top:" + t * 100 + "%;width:" + w * 100 + "%;height:" + h * 100 + '%"></i>').join("")).join("");
      if (layer.dataset.html !== html) { layer.innerHTML = html; layer.dataset.html = html; }
    }
  }
  const redraw = PR.debounce(draw, 30);
  PR.drawPdfNotes = draw;
  ["reader", "remote", "rendered", "dock", "pages-rendered"].forEach((ev) => PR.on(ev, () => setTimeout(redraw, 0)));
  new MutationObserver((records) => {
    if (records.some((r) => [...r.addedNodes].some((x) => x.nodeType === 1 && (x.matches?.(".pdf-page-surface, .pv-page, .orig-page") || x.querySelector?.(".pdf-page-surface, .pv-page")))))
      redraw();
  }).observe(document.body, { childList: true, subtree: true });

  /* 点到哪条划线：文字层盖在上面，按点击位置找 */
  function noteAt(node, e) {
    const r = node.getBoundingClientRect(), x = (e.clientX - r.left) / r.width, y = (e.clientY - r.top) / r.height, page = pageNum(node);
    let best = null;
    for (const n of pdfNotes()) {
      if (n.pdf.page !== page) continue;
      for (const [l, t, w, h] of n.pdf.rects) {
        if (x >= l && x <= l + w && y >= t - .002 && y <= t + h + .002 && (!best || w * h < best.a)) best = { n, a: w * h };
      }
    }
    return best && best.n;
  }
  document.addEventListener("click", (e) => {
    if (document.body.classList.contains("pv-snipping") || e.button !== 0) return;
    const node = e.target.closest?.(PAGE_SEL);
    const sel = getSelection();
    if (!node || (sel && !sel.isCollapsed)) return;
    const n = noteAt(node, e);
    if (!n) return;
    e.preventDefault(); e.stopImmediatePropagation();
    const mark = node.querySelector('.pdf-hl[data-note="' + CSS.escape(n.id) + '"]') || node;
    if (n.kind !== "highlight" || (n.body || "").trim()) { PR.editPdfNote(n.id); flash(n.id); return; }
    menu(mark, n);
  }, true);
  document.addEventListener("mousemove", PR.debounce((e) => {
    const node = e.target.closest?.(PAGE_SEL);
    if (node) node.classList.toggle("on-pdf-note", !!noteAt(node, e));
  }, 30), { passive: true });

  const canAsk = () => PR.store.mode === "server" && PR.feature("chat") && PR.canChat?.();
  function menu(mark, n) {
    PR.popover(mark, '<div class="hd">' + PR.t("我的划线") + '</div><div class="hl-edit"><span class="dots pen-marker">' + PR.HL_COLORS.map(([c, name]) =>
      '<button data-pdfn-color="' + c + '" title="' + name + '" class="dot-' + c + ((n.color || "yellow") === c ? " on" : "") + '"></button>').join("") + "</span></div>" +
      '<div style="display:flex;gap:6px;flex-wrap:wrap"><button class="btn sm line" data-pdfn="note">' + PR.t("写笔记") + '</button><button class="btn sm line" data-pdfn="question">' + PR.t("提问") + "</button>" +
      (canAsk() ? '<button class="btn sm line" data-pdfn="explain">' + PR.t("解释") + '</button><button class="btn sm line" data-pdfn="ask">' + PR.t("问 AI") + "</button>" : "") +
      '<button class="btn sm line" data-pdfn="copy">' + PR.t("复制") + '</button><button class="btn sm danger" data-pdfn="del">' + PR.t("删除划线") + "</button></div>", { sticky: true });
    PR.$("#popover").onclick = (ev) => {
      const c = ev.target.closest("[data-pdfn-color]"), b = ev.target.closest("[data-pdfn]");
      if (!c && !b) return;
      PR.hidePopover();
      if (c) { PR.saveNote({ ...n, color: c.dataset.pdfnColor }); return; }
      const act = b.dataset.pdfn;
      if (act === "del") { PR.commit({ op: "note_del", id: n.id }); PR.toast(PR.t("已取消划线"), { label: PR.t("撤销"), fn: () => PR.undoAnnotation(n.id) }, 2600); return; }
      if (act === "copy") { navigator.clipboard.writeText(n.quote || "").then(() => PR.toast(PR.t("已复制"))); return; }
      const ref = [{ anchor: "orig-" + n.pdf.page, quote: n.quote || "" }];  // AI 拿到这一页的全文
      if (act === "explain") { PR.chatQuick(PR.readingPrompts.text("pdfText", n.quote), ref); return; }
      if (act === "ask") { PR.chatAsk({ refs: ref, draft: "" }); return; }
      PR.saveNote({ ...n, kind: act });
      PR.editPdfNote(n.id);
    };
  }

  /* 从笔记面板跳回原页上的这条划线 */
  function flash(id) {
    PR.$$('.pdf-hl[data-note="' + CSS.escape(id) + '"]').forEach((m) => { m.classList.remove("flash"); void m.offsetWidth; m.classList.add("flash"); });
  }
  PR.jumpToPdfNote = function (n) {
    if (!n || !n.pdf) return false;
    draw();
    const inMain = PR.$('#paper .pdf-hl[data-note="' + CSS.escape(n.id) + '"]');
    if (inMain) { PR.centerOn ? PR.centerOn(inMain, true) : inMain.scrollIntoView({ block: "center" }); flash(n.id); return true; }
    const page = document.getElementById("orig-" + n.pdf.page);
    if (page) {
      PR.jumpTo("orig-" + n.pdf.page, { noFlash: true, instant: true });
      setTimeout(() => { draw(); const m = PR.$('#paper .pdf-hl[data-note="' + CSS.escape(n.id) + '"]'); if (m) { m.scrollIntoView({ block: "center" }); flash(n.id); } }, 60);
      return true;
    }
    return false;
  };
  /* 笔记面板排序：只有原页的论文按页码和页内位置 */
  PR.pdfNoteOrder = (n) => n.pdf.page * 10 + Math.min(.999, Math.max(0, (n.pdf.rects[0] || [0, 0])[1])) * 9;
})(window.PR);
