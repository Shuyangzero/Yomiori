/* 原版 PDF 页上手写：钢笔、荧光笔、橡皮，撤销 / 重做。
   思路借自 PaperRead 的手写注记（MIT，YuriyLin、LiangXiLin）。那边笔迹贴在译文段落上，段落一改就得藏起来；
   这里画在原页上：每一笔记页码和相对页宽高的 0–1 坐标，粗细按千分之几页宽，缩放、换窗口宽度都对得上。
   存在 reader.json 的 ink 里（ink / ink_del 两种操作），离线版也能画、能导出后并回。 */
(function (PR) {
  "use strict";
  const S = PR.state;
  const PAGE_SEL = "#pageview .pv-page, #paper .orig-page .pdf-page-surface";
  const NS = "http://www.w3.org/2000/svg";
  const COLORS = ["#1f2328", "#d94b4b", "#2878c8", "#27845b"];
  const MARKER = ["#f2c94c", "#7ed37f", "#7cb8f2", "#f28c8c"];
  const WIDTHS = { pen: [1.6, 2.6, 4.2], marker: [10, 16, 24] };
  const ERASE_R = 0.012;
  const pageNum = (node) => node.dataset.n ? Number(node.dataset.n) : Number(node.closest(".orig-page")?.id.slice(5));
  const strokes = () => Object.values(S.reader.ink || {}).filter((s) => s && !s.deleted && Array.isArray(s.points));
  const round = (v) => Math.round(v * 10000) / 10000;
  let active = false, tool = "pen", hidden = PR.ls.get("yomiori-ink-hidden", false);
  let color = PR.ls.get("yomiori-ink-color", { pen: COLORS[0], marker: MARKER[0] });
  let size = PR.ls.get("yomiori-ink-size", { pen: 1, marker: 1 });
  let drawing = null, erasing = null;
  const undo = [], redo = [];

  /* 页面宽高比：优先用论文元数据里的页面尺寸，没有再量元素 */
  function ratio(node, page) {
    const p = ((S.paper && S.paper.meta && S.paper.meta.pages) || [])[page - 1];
    if (p && p.w > 0 && p.h > 0) return p.h / p.w;
    return node.clientWidth ? node.clientHeight / node.clientWidth : 1.3;
  }
  function pathData(points, r) {
    const pts = points.map(([x, y]) => [x * 1000, y * 1000 * r]);
    if (pts.length === 1) { const [x, y] = pts[0]; return "M" + x.toFixed(1) + " " + y.toFixed(1) + "h.1"; }
    let d = "M" + pts[0][0].toFixed(1) + " " + pts[0][1].toFixed(1);
    for (let i = 1; i < pts.length - 1; i++) {
      const mx = (pts[i][0] + pts[i + 1][0]) / 2, my = (pts[i][1] + pts[i + 1][1]) / 2;
      d += "Q" + pts[i][0].toFixed(1) + " " + pts[i][1].toFixed(1) + " " + mx.toFixed(1) + " " + my.toFixed(1);
    }
    const last = pts[pts.length - 1];
    return d + "L" + last[0].toFixed(1) + " " + last[1].toFixed(1);
  }
  function pathEl(s, r) {
    const p = document.createElementNS(NS, "path");
    p.setAttribute("d", pathData(s.points, r));
    p.setAttribute("stroke", s.color);
    p.setAttribute("stroke-width", s.width);
    p.setAttribute("data-ink", s.id);
    if (s.pen === "marker") p.setAttribute("class", "marker");
    return p;
  }

  /* ---------- 画到页上 ---------- */
  function layerOf(node, page, make) {
    let svg = node.querySelector(":scope > .pdf-ink-layer");
    if (!svg && make) {
      svg = document.createElementNS(NS, "svg");
      svg.setAttribute("class", "pdf-ink-layer");
      svg.setAttribute("aria-hidden", "true");
      svg.setAttribute("preserveAspectRatio", "none");
      node.append(svg);
    }
    if (svg) svg.setAttribute("viewBox", "0 0 1000 " + (1000 * ratio(node, page)).toFixed(1));
    return svg;
  }
  function draw() {
    const byPage = new Map();
    for (const s of strokes()) (byPage.get(s.page) || byPage.set(s.page, []).get(s.page)).push(s);
    for (const node of PR.$$(PAGE_SEL)) {
      const page = pageNum(node), list = byPage.get(page) || [];
      const svg = layerOf(node, page, list.length > 0 || active);
      if (!svg) continue;
      const key = list.map((s) => s.id + s.updated).join("|") + ":" + svg.getAttribute("viewBox");
      if (svg.dataset.key === key) continue;
      svg.dataset.key = key;
      svg.replaceChildren(...list.map((s) => pathEl(s, ratio(node, page))));
    }
  }
  const redraw = PR.debounce(draw, 30);
  PR.drawPdfInk = draw;
  ["reader", "remote", "rendered", "dock", "pages-rendered"].forEach((ev) => PR.on(ev, () => setTimeout(redraw, 0)));
  new MutationObserver((records) => {
    if (records.some((r) => [...r.addedNodes].some((x) => x.nodeType === 1 && (x.matches?.(".pdf-page-surface, .pv-page, .orig-page") || x.querySelector?.(".pdf-page-surface, .pv-page")))))
      redraw();
  }).observe(document.body, { childList: true, subtree: true });

  /* ---------- 提交和撤销 ---------- */
  function put(stroke) { PR.commit({ op: "ink", stroke }); }
  function remove(id) { PR.commit({ op: "ink_del", id }); }
  function record(entry) { undo.push(entry); if (undo.length > 200) undo.shift(); redo.length = 0; bar(); }
  function step(from, to, back) {
    const e = from.pop();
    if (!e) return;
    const add = (list) => list.forEach((s) => put({ ...s })), del = (list) => list.forEach((s) => remove(s.id));
    if (e.type === "add") (back ? del : add)(e.strokes); else (back ? add : del)(e.strokes);
    to.push(e);
    bar();
  }
  PR.ink = {
    get active() { return active; },
    toggle(force) { setActive(force != null ? force : !active); },
    undo: () => step(undo, redo, true),
    redo: () => step(redo, undo, false),
  };

  /* ---------- 笔和橡皮 ---------- */
  function pointIn(node, e) {
    const r = node.getBoundingClientRect();
    return [round((e.clientX - r.left) / r.width), round((e.clientY - r.top) / r.height)];
  }
  function near(s, x, y, r, rad) {
    const pad = rad + s.width / 2000;
    for (let i = 0; i < s.points.length; i++) {
      const [ax, ay] = s.points[i], [bx, by] = s.points[i + 1] || s.points[i];
      // 按页宽算距离：y 乘宽高比
      const dx = bx - ax, dy = (by - ay) * r, px = x - ax, py = (y - ay) * r;
      const t = dx || dy ? Math.max(0, Math.min(1, (px * dx + py * dy) / (dx * dx + dy * dy))) : 0;
      if (Math.hypot(px - t * dx, py - t * dy) <= pad) return true;
    }
    return false;
  }
  function eraseAt(node, e) {
    const page = pageNum(node), [x, y] = pointIn(node, e), r = ratio(node, page);
    for (const s of strokes()) {
      if (s.page !== page || erasing.gone.has(s.id) || !near(s, x, y, r, ERASE_R)) continue;
      erasing.gone.add(s.id);
      erasing.strokes.push(JSON.parse(JSON.stringify(s)));
      remove(s.id);
    }
  }
  document.addEventListener("pointerdown", (e) => {
    if (!active || e.button !== 0) return;
    const node = e.target.closest?.(PAGE_SEL);
    if (!node) return;
    e.preventDefault(); e.stopPropagation();
    getSelection()?.removeAllRanges();
    node.setPointerCapture?.(e.pointerId);
    if (tool === "eraser") { erasing = { node, gone: new Set(), strokes: [] }; eraseAt(node, e); return; }
    const page = pageNum(node), svg = layerOf(node, page, true);
    const pen = tool === "marker" ? "marker" : "pen";
    drawing = { node, page, stroke: { id: PR.uid("ink"), page, points: [pointIn(node, e)], width: WIDTHS[pen][size[pen]] || WIDTHS[pen][1], color: color[pen] } };
    if (pen === "marker") drawing.stroke.pen = "marker";
    drawing.el = pathEl(drawing.stroke, ratio(node, page));
    svg.append(drawing.el);
  }, true);
  document.addEventListener("pointermove", (e) => {
    if (erasing) { eraseAt(erasing.node, e); return; }
    if (!drawing) return;
    const p = pointIn(drawing.node, e), pts = drawing.stroke.points, last = pts[pts.length - 1];
    if (Math.hypot(p[0] - last[0], p[1] - last[1]) < 0.0012 || pts.length >= 4000) return;
    if (drawing.stroke.pen === "marker" && e.shiftKey) p[1] = pts[0][1];  // 按住 Shift 画水平的荧光笔
    pts.push(p);
    drawing.el.setAttribute("d", pathData(pts, ratio(drawing.node, drawing.page)));
  }, true);
  function finish() {
    if (erasing) { if (erasing.strokes.length) record({ type: "del", strokes: erasing.strokes }); erasing = null; return; }
    if (!drawing) return;
    const s = drawing.stroke;
    drawing.el.remove();
    drawing = null;
    put(s);
    record({ type: "add", strokes: [JSON.parse(JSON.stringify(s))] });
  }
  document.addEventListener("pointerup", finish, true);
  document.addEventListener("pointercancel", finish, true);
  document.addEventListener("click", (e) => { if (active && e.target.closest?.(PAGE_SEL)) { e.preventDefault(); e.stopImmediatePropagation(); } }, true);
  document.addEventListener("keydown", (e) => {
    if (!active || e.target.closest?.("input, textarea, [contenteditable]")) return;
    const mod = e.ctrlKey || e.metaKey;
    if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); setActive(false); }
    else if (mod && e.key.toLowerCase() === "z") { e.preventDefault(); e.shiftKey ? PR.ink.redo() : PR.ink.undo(); }
    else if (mod && e.key.toLowerCase() === "y") { e.preventDefault(); PR.ink.redo(); }
    else if (!mod && !e.altKey && ["p", "h", "e"].includes(e.key.toLowerCase())) { e.preventDefault(); tool = { p: "pen", h: "marker", e: "eraser" }[e.key.toLowerCase()]; bar(); }
  }, true);

  /* ---------- 工具条 ---------- */
  const tools = document.createElement("div");
  tools.id = "inkTools";
  tools.className = "ink-tools";
  tools.setAttribute("role", "toolbar");
  tools.setAttribute("aria-label", PR.t("手写工具"));
  tools.hidden = true;
  document.body.append(tools);
  const svg = (d) => '<svg viewBox="0 0 24 24" aria-hidden="true">' + d + "</svg>";
  const ICON = {
    pen: svg('<path d="M15.5 4.5l4 4L9 19H5v-4z"/>'),
    marker: svg('<path d="M9 15l-2.5 4.5H4l1.5-3"/><path d="M8.5 15.5l-2-2L15 5l4 4-8.5 8.5z"/>'),
    eraser: svg('<path d="M8.5 19.5h11"/><path d="M4.6 14.6l8.8-8.8a2 2 0 0 1 2.8 0l2 2a2 2 0 0 1 0 2.8L11 17.8H7.8z"/><path d="M9 10l5 5"/>'),
    undo: svg('<path d="M9 7L4.5 11.5 9 16"/><path d="M5 11.5h9a5 5 0 0 1 0 10h-2"/>'),
    redo: svg('<path d="M15 7l4.5 4.5L15 16"/><path d="M19 11.5h-9a5 5 0 0 0 0 10h2"/>'),
    eye: () => svg(hidden ? '<path d="M3 3l18 18"/><path d="M10.6 6.1A9.8 9.8 0 0 1 12 6c5 0 8.5 4.5 9.5 6-.5.8-1.6 2.2-3.1 3.5M6.3 7.8C4.6 9 3.3 10.7 2.5 12c1 1.5 4.5 6 9.5 6 1.4 0 2.7-.3 3.8-.9"/>' : '<path d="M2.5 12C3.5 10.5 7 6 12 6s8.5 4.5 9.5 6c-1 1.5-4.5 6-9.5 6s-8.5-4.5-9.5-6z"/><circle cx="12" cy="12" r="2.6"/>'),
  };
  function bar() {
    if (!active) { tools.hidden = true; return; }
    const pen = tool === "marker" ? "marker" : "pen";
    const palette = (tool === "marker" ? MARKER : COLORS);
    tools.hidden = false;
    tools.innerHTML =
      '<div class="seg">' + [["pen", PR.t("钢笔（P）")], ["marker", PR.t("荧光笔（H）")], ["eraser", PR.t("橡皮（E）")]].map(([k, l]) =>
        '<button type="button" data-ink-tool="' + k + '" class="' + (tool === k ? "on" : "") + '" title="' + l + '" aria-label="' + l + '" aria-pressed="' + (tool === k) + '">' + ICON[k] + "</button>").join("") + "</div>" +
      (tool === "eraser" ? "" :
        '<span class="ink-colors">' + palette.map((c) => '<button type="button" data-ink-color="' + c + '" class="' + (color[pen] === c ? "on" : "") + '" style="--c:' + c + '" title="' + PR.t("颜色") + '" aria-label="' + PR.t("颜色") + '"></button>').join("") + "</span>" +
        '<span class="ink-sizes">' + [0, 1, 2].map((i) => '<button type="button" data-ink-size="' + i + '" class="' + (size[pen] === i ? "on" : "") + '" title="' + [PR.t("细"), PR.t("中"), PR.t("粗")][i] + '" aria-label="' + [PR.t("细"), PR.t("中"), PR.t("粗")][i] + '"><i style="--w:' + (3 + i * 3) + 'px"></i></button>').join("") + "</span>") +
      '<span class="ink-sep"></span>' +
      '<button type="button" data-ink-act="undo" title="' + PR.t("撤销（Ctrl+Z）") + '" aria-label="' + PR.t("撤销") + '"' + (undo.length ? "" : " disabled") + ">" + ICON.undo + "</button>" +
      '<button type="button" data-ink-act="redo" title="' + PR.t("重做（Ctrl+Y）") + '" aria-label="' + PR.t("重做") + '"' + (redo.length ? "" : " disabled") + ">" + ICON.redo + "</button>" +
      '<button type="button" data-ink-act="hide" title="' + (hidden ? PR.t("显示笔迹") : PR.t("隐藏笔迹")) + '" aria-pressed="' + hidden + '">' + ICON.eye() + "</button>" +
      '<button type="button" class="btn sm primary" data-ink-act="done">' + PR.t("完成") + "</button>";
  }
  tools.addEventListener("click", (e) => {
    const t = e.target.closest("[data-ink-tool]"), c = e.target.closest("[data-ink-color]"), z = e.target.closest("[data-ink-size]"), a = e.target.closest("[data-ink-act]");
    const pen = tool === "marker" ? "marker" : "pen";
    if (t) tool = t.dataset.inkTool;
    if (c) { color = { ...color, [pen]: c.dataset.inkColor }; PR.ls.set("yomiori-ink-color", color); }
    if (z) { size = { ...size, [pen]: Number(z.dataset.inkSize) }; PR.ls.set("yomiori-ink-size", size); }
    if (a) {
      const act = a.dataset.inkAct;
      if (act === "undo") PR.ink.undo();
      if (act === "redo") PR.ink.redo();
      if (act === "done") return setActive(false);
      if (act === "hide") { hidden = !hidden; PR.ls.set("yomiori-ink-hidden", hidden); document.body.classList.toggle("ink-hidden", hidden); }
    }
    bar();
  });
  document.body.classList.toggle("ink-hidden", hidden);

  function setActive(on) {
    if (on && !PR.$(PAGE_SEL)) {
      if (PR.togglePages && !PR.pdfMain?.()) PR.togglePages(true);
      else return PR.toast(PR.t("这篇没有原版 PDF 页，没法手写"));
    }
    active = !!on;
    if (active && hidden) { hidden = false; PR.ls.set("yomiori-ink-hidden", false); document.body.classList.remove("ink-hidden"); }
    document.body.classList.toggle("pdf-inking", active);
    if (active) { PR.stopSnip?.(); PR.hidePopover?.(); }
    bar();
    draw();
    PR.emit("ink", { active });
  }
})(window.PR);
