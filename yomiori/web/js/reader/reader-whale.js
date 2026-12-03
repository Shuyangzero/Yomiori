/* WhalePaper 式阅读工作区（借 datawhalechina/whale-paper-pal 的交互理念）：
   - 右侧常驻工具栏：AI 对话、速览、框选、原页、笔记、图表、导图，一键打开对应侧栏或直接提问；
   - 在 PDF 原页上框选一块区域（图、表、公式或一段文字）直接问 AI：截图随问题一起发，相交段落作上下文；
     框选模式下指到图表、公式会自动吸附它的范围，单击即选中；
   - 在 PDF 原页的文字层里选中文字，也能直接解释、翻译、提问（快捷键 E / T / Enter）；
   - 导入时选“直接读 PDF”的论文以原版 PDF 为正文：顶栏有页码、缩放和选择 / 框选工具，
     没有版面数据时由本地服务按题注和公式编号找图、表、公式范围，单击即可问。 */
(function (PR) {
  "use strict";
  const S = PR.state;
  const ai = () => PR.store.mode === "server" && PR.feature("chat") && PR.canChat?.();
  const pagesOn = () => PR.feature("pages") && S.paper?.meta?.source_type !== "web" && ((S.paper.meta || {}).pages || []).length > 0;

  // 没有正文块、只有原页图的论文（导入时选了“直接读 PDF”）：原版 PDF 就是正文
  const pdfMain = () => !!S.paper && S.paper.meta?.source_type !== "web" && !(S.paper.blocks || []).length && ((S.paper.meta || {}).pages || []).length > 0;
  PR.pdfMain = pdfMain;
  const target = () => PR.targetName((S.paper?.meta || {}).target || PR.target);

  /* ---------- 提问模板 ---------- */
  const PROMPTS = {
    explain: () => PR.t("解释引用的这段：先用一两句话说清它在讲什么，再解释其中的关键术语和符号，最后说明它在论文论证中起什么作用。"),
    overview: () => PR.t("为这篇论文写一份结构化速览，用以下小标题：一句话概述、研究问题与动机、方法要点、主要结果、局限与可改进之处。每节 2–4 条要点，涉及具体内容时注明出处章节。"),
    method: () => PR.t("把这篇论文的方法拆开讲：输入输出是什么、由哪几个关键模块或步骤组成、每一步为什么这样设计、和最接近的已有方法相比改了什么。最后用一个简单例子走一遍流程。"),
    critique: () => PR.t("以审稿人的角度评价这篇论文：列出主要贡献、实验是否足以支撑结论、潜在的漏洞或混杂因素，以及你会追问作者的三个问题。"),
    region: (page) => PR.t("解释我在第 {page} 页框选的这块区域。如果是图或表，说明它展示了什么、怎么读、能得出什么结论；如果是公式，逐项解释符号和含义；如果是文字，讲清要点及在论文中的作用。", { page }),
    regionTranslate: (page) => PR.t("把我在第 {page} 页框选区域里的文字翻译成{lang}，公式、变量名和专有名词保留原文。", { page, lang: target() }),
    pdfTranslate: (text) => PR.t("把原文里的这段话翻译成{lang}，公式、变量名和专有名词保留原文：「{text}」", { lang: target(), text }),
    pdfText: (text) => PR.t("解释原文里的这段话：「{text}」。先说清它在讲什么，再解释关键术语，最后说明它在论文论证中的作用。", { text }),
  };
  PR.readingPrompts = {
    text: (key, arg) => (PROMPTS[key] || PROMPTS.overview)(arg),
    cards: () => [
      { key: "overview", title: PR.t("速览全文"), hint: PR.t("问题、方法、结果、局限") },
      { key: "method", title: PR.t("拆解方法"), hint: PR.t("模块、动机、和已有方法的差别") },
      { key: "critique", title: PR.t("审稿视角"), hint: PR.t("贡献、证据和漏洞") },
    ],
  };

  /* ---------- 右侧工具栏 ---------- */
  const svg = (d) => '<svg viewBox="0 0 24 24" aria-hidden="true">' + d + "</svg>";
  const ICON = {
    chat: svg('<path d="M5 18.5V7a3 3 0 0 1 3-3h8a3 3 0 0 1 3 3v6a3 3 0 0 1-3 3H8.5z"/><path d="M9 9.5h6M9 12.5h3.5"/>'),
    overview: svg('<path d="M12 3.5l1.6 4.3 4.4.3-3.4 2.8 1.1 4.3L12 12.8l-3.7 2.4 1.1-4.3L6 8.1l4.4-.3z"/><path d="M6 19.5h12"/>'),
    snip: svg('<path d="M4 8V5.5A1.5 1.5 0 0 1 5.5 4H8M16 4h2.5A1.5 1.5 0 0 1 20 5.5V8M20 16v2.5a1.5 1.5 0 0 1-1.5 1.5H16M8 20H5.5A1.5 1.5 0 0 1 4 18.5V16"/><path d="M9.5 12h5M12 9.5v5"/>'),
    pages: svg('<path d="M7 3.5h7l4 4V19a1.5 1.5 0 0 1-1.5 1.5h-9.5A1.5 1.5 0 0 1 5.5 19V5A1.5 1.5 0 0 1 7 3.5z"/><path d="M14 3.5V8h4"/><path d="M8.5 12.5h7M8.5 15.5h5"/>'),
    notes: svg('<path d="M15.5 4.5l4 4L9 19H5v-4z"/><path d="M13 7l4 4"/>'),
    gallery: svg('<rect x="3.5" y="5" width="17" height="14" rx="2"/><path d="M3.5 15.5l4.5-4 4 3.5 3-2.5 5 4"/><circle cx="15.5" cy="9" r="1.4"/>'),
    map: svg('<circle cx="6" cy="12" r="2"/><circle cx="18" cy="6" r="2"/><circle cx="18" cy="18" r="2"/><path d="M8 11.2l8-4.2M8 12.8l8 4.2"/>'),
    marks: svg('<path d="M4 19.5h16"/><path d="M6.5 15.5l7.8-7.8 3 3-7.8 7.8H6.5z"/><path d="M17 4.2l.6 1.6 1.6.6-1.6.6-.6 1.6-.6-1.6-1.6-.6 1.6-.6z"/>'),
    ink: svg('<path d="M4 18.5c2.5-.2 3.5-2.5 5.5-2.5 2.2 0 2 2.5 4.5 2.5 1.6 0 2.6-1 3.5-2"/><path d="M15 4.5l3.5 3.5-6.5 6.5H8.5V11z"/>'),
  };
  const ITEMS = [
    { key: "chat", label: () => PR.t("AI 对话"), show: ai, on: () => PR.dockVisible("chat"), run: () => PR.toggleChat(!PR.dockVisible("chat")) },
    { key: "overview", label: () => PR.t("速览"), show: ai, run: () => PR.chatQuick(PROMPTS.overview()) },
    { key: "snip", label: () => PR.t("框选"), show: () => ai() && (pagesOn() || pdfMain()), on: () => snipping, run: () => snipping ? stopSnip() : PR.startSnip() },
    { key: "marks", label: () => PR.t("划重点"), show: () => !!(PR.smartMarksAvailable && PR.smartMarksAvailable()), on: () => false, run: () => PR.smartMarks.open() },
    { key: "ink", label: () => PR.t("手写"), show: () => !!PR.ink && (pagesOn() || pdfMain()), on: () => !!PR.ink?.active, run: () => PR.ink.toggle() },
    { gap: true },
    { key: "pages", label: () => PR.t("原页"), show: () => pagesOn() && !pdfMain(), on: () => PR.dockVisible("pages"), run: () => PR.togglePages() },
    { key: "notes", label: () => PR.t("笔记"), show: () => true, on: () => PR.dockVisible("notes"), run: () => PR.toggleNotesPanel() },
    { key: "gallery", label: () => PR.t("图表"), show: () => !!PR.renderDockResource, on: () => PR.dockVisible("gallery"), run: () => PR.dockVisible("gallery") ? PR.closeDockTab("gallery") : PR.openSide("gallery") },
    { key: "map", label: () => PR.t("导图"), show: () => !!PR.renderDockResource, on: () => PR.dockVisible("map"), run: () => PR.dockVisible("map") ? PR.closeDockTab("map") : PR.openSide("map") },
  ];
  const rail = document.createElement("nav");
  rail.id = "toolRail"; rail.setAttribute("aria-label", PR.t("阅读工具"));
  document.body.append(rail);
  document.body.classList.add("has-rail");
  function drawRail() {
    if (!S.paper) return;
    const items = ITEMS.filter(i => i.gap || i.show());
    rail.innerHTML = items.map((i, n) => i.gap ? (n && !items[n - 1].gap && n < items.length - 1 ? '<i class="rail-gap"></i>' : "")
      : '<button type="button" data-rail="' + i.key + '" aria-pressed="' + String(!!(i.on && i.on())) + '" title="' + PR.esc(i.label()) + '">' + ICON[i.key] + "<span>" + PR.esc(i.label()) + "</span></button>").join("");
  }
  rail.addEventListener("click", (e) => {
    const b = e.target.closest("[data-rail]");
    const item = b && ITEMS.find(i => i.key === b.dataset.rail);
    if (item) { item.run(); drawRail(); }
  });
  PR.on("dock", drawRail);
  PR.on("rendered", drawRail);
  PR.on("features", drawRail);
  PR.on("ink", drawRail);

  /* ---------- PDF 原页框选（右侧原页面板，和“直接读 PDF”时中间的原页） ---------- */
  const PAGE_SEL = "#pageview .pv-page, #paper .orig-page .pdf-page-surface";
  const pageList = () => (S.paper.meta || {}).pages || [];
  const pageNum = (node) => node.dataset.n ? Number(node.dataset.n) : Number(node.closest(".orig-page")?.id.slice(5));
  const regionsOf = (loc) => !loc ? [] : loc.regions?.length ? loc.regions :
    (loc.boxes?.length ? loc.boxes : [loc.box]).filter(Boolean).map(box => ({ page: loc.page, box }));
  const overlap = (a, b) => Math.max(0, Math.min(a[2], b[2]) - Math.max(a[0], b[0])) * Math.max(0, Math.min(a[3], b[3]) - Math.max(a[1], b[1]));
  const area = (b) => Math.max(0, b[2] - b[0]) * Math.max(0, b[3] - b[1]);
  const isVisual = (block) => !!block && (PR.media?.isMedia?.(block) || block.type === "math" || block.type === "equation" || block.type === "table" || block.type === "figure");
  const hasLayout = () => Object.keys(S.layout || {}).length > 0;
  /* 这一页上和 box 相交的段落（按相交面积排序），作文字上下文 */
  function blocksIn(page, box, limit = 4) {
    const hits = [];
    for (const id in S.layout || {}) {
      if (!PR.blockById[id]) continue;
      for (const r of regionsOf(S.layout[id])) {
        if (r.page !== page || !r.box) continue;
        const o = overlap(r.box, box);
        if (o > 0 && o >= Math.min(area(r.box), area(box)) * 0.15) { hits.push({ id, o }); break; }
      }
    }
    return hits.sort((a, b) => b.o - a.o).slice(0, limit).map(h => h.id);
  }
  /* 没有整理过的 PDF 没有版面数据：向本地服务要这一页按题注、公式编号找出的图、表、公式范围 */
  const detected = new Map();
  function pdfRegions(page) {
    if (detected.has(page)) return detected.get(page) || [];
    if (PR.store.mode !== "server" || !PR.pid || !page) return [];
    detected.set(page, null);
    fetch("/api/p/" + encodeURIComponent(PR.pid) + "/visual-regions?page=" + page)
      .then(r => r.ok ? r.json() : { regions: [] })
      .then(d => detected.set(page, Array.isArray(d.regions) ? d.regions : []))
      .catch(() => detected.set(page, []));
    return [];
  }
  const regionLabel = (r) => r.kind === "table" ? (r.num ? PR.t("表 {n}", { n: r.num }) : PR.t("表"))
    : r.kind === "formula" ? PR.t("公式 ({n})", { n: r.num }) : (r.num ? PR.t("图 {n}", { n: r.num }) : PR.t("图"));
  /* 指针下面的图、表、公式 */
  function visualAt(page, x, y) {
    let best = null;
    const take = (box, label) => {
      const [x0, y0, x1, y1] = box;
      if (x >= x0 && x <= x1 && y >= y0 && y <= y1 && (!best || area(box) < area(best.box))) best = { box, label };
    };
    if (hasLayout()) {
      for (const id in S.layout) {
        if (!isVisual(PR.blockById[id])) continue;
        for (const r of regionsOf(S.layout[id])) if (r.page === page && r.box) take(r.box, PR.media?.label?.(PR.blockById[id]) || "");
      }
    } else for (const r of pdfRegions(page)) if (Array.isArray(r.box)) take(r.box, regionLabel(r));
    return best;
  }

  let snipping = false, drag = null, chosen = null;
  const bar = document.createElement("div");
  bar.id = "snipbar"; bar.className = "popover"; bar.setAttribute("role", "toolbar");
  document.body.append(bar);
  const scroller = () => PR.$("#pageview .pv-scroll");
  function headButton() {
    const head = PR.$("#pageview .pv-head");
    if (!head || head.querySelector('[data-pv="snip"]')) return;
    const b = document.createElement("button");
    b.type = "button"; b.className = "btn sm pv-snip-btn"; b.dataset.pv = "snip";
    b.innerHTML = ICON.snip + "<span>" + PR.t("框选问 AI") + "</span>";
    b.title = PR.t("在原页上拖出一块区域（图、表、公式或文字）直接问 AI；Esc 退出");
    head.querySelector(".pv-follow")?.before(b);
    b.addEventListener("click", () => snipping ? stopSnip() : PR.startSnip());
  }
  headButton();

  PR.startSnip = function () {
    if (!ai()) return PR.toast(PR.t("先在设置里配置问 AI 用的模型"));
    if (!pdfMain() && !pagesOn()) return PR.toast(PR.t("这篇没有 PDF 原页，可以在正文里选中文字问 AI"));
    if (!pdfMain() && !PR.dockVisible("pages")) PR.togglePages(true);
    if (PR.ink?.active) PR.ink.toggle(false);
    snipping = true; clearChoice();
    document.body.classList.add("pv-snipping");
    PR.$('[data-pv="snip"]')?.setAttribute("aria-pressed", "true");
    PR.toast(PR.t("在原页上拖出要问的区域，或单击图表、公式；Esc 退出"), null, 2600);
    drawRail(); drawTools();
  };
  function stopSnip() {
    snipping = false; drag = null; clearChoice();
    document.body.classList.remove("pv-snipping");
    PR.$$(".pv-snip-hint").forEach(n => n.remove());
    PR.$('[data-pv="snip"]')?.setAttribute("aria-pressed", "false");
    drawRail(); drawTools();
  }
  PR.stopSnip = stopSnip;
  function clearChoice() {
    chosen = null; bar.classList.remove("open");
    PR.$$(".pv-snip-box").forEach(n => n.remove());
  }
  const pageOf = (target) => target.closest?.(PAGE_SEL);
  function point(node, e) {
    const r = node.getBoundingClientRect();
    return [Math.max(0, Math.min(1, (e.clientX - r.left) / r.width)), Math.max(0, Math.min(1, (e.clientY - r.top) / r.height))];
  }
  function drawBox(node, box, cls) {
    let el = node.querySelector(":scope > ." + cls.split(" ")[0]);
    if (!el) { el = document.createElement("div"); node.append(el); }
    el.className = cls;
    Object.assign(el.style, { left: box[0] * 100 + "%", top: box[1] * 100 + "%", width: (box[2] - box[0]) * 100 + "%", height: (box[3] - box[1]) * 100 + "%" });
    return el;
  }
  const clearHints = (keep) => PR.$$(".pv-snip-hint").forEach(n => { if (n.parentNode !== keep) n.remove(); });
  function choose(node, page, box) {
    const pad = 0.004;
    box = [Math.max(0, box[0] - pad), Math.max(0, box[1] - pad), Math.min(1, box[2] + pad), Math.min(1, box[3] + pad)];
    clearHints();
    chosen = { page, box, node };
    showBar(drawBox(node, box, "pv-snip-box"));
  }
  // 捕获阶段拦下：框选时不触发原页的“点段落跳到译文”、也不开始选文字
  document.addEventListener("pointerdown", (e) => {
    if (!snipping || e.button !== 0) return;
    const node = pageOf(e.target);
    if (!node) return;
    e.preventDefault(); e.stopPropagation();
    clearChoice();
    const start = point(node, e);
    drag = { node, page: pageNum(node), start, box: [...start, ...start], moved: false, id: e.pointerId };
    try { node.setPointerCapture?.(e.pointerId); } catch { /* 合成事件或指针已松开 */ }
  }, true);
  document.addEventListener("pointermove", (e) => {
    if (drag) {
      const [x, y] = point(drag.node, e), [sx, sy] = drag.start;
      drag.box = [Math.min(sx, x), Math.min(sy, y), Math.max(sx, x), Math.max(sy, y)];
      if (!drag.moved && (Math.abs(x - sx) > 0.006 || Math.abs(y - sy) > 0.006)) drag.moved = true;
      if (drag.moved) { drawBox(drag.node, drag.box, "pv-snip-box"); clearHints(); }
      return;
    }
    // 框选模式下，或“直接读 PDF”的选择模式下（没按住鼠标时），指到图表、公式就提示它的范围
    if (!snipping && !(pdfMain() && !e.buttons && ai())) return;
    const node = pageOf(e.target);
    clearHints(node);
    if (!node || (!snipping && !node.closest("#paper"))) return;
    const [x, y] = point(node, e), hit = visualAt(pageNum(node), x, y);
    if (hit) drawBox(node, hit.box, "pv-snip-hint" + (snipping ? "" : " soft")).dataset.label = (hit.label ? hit.label + " · " : "") + PR.t("单击问 AI");
    else node.querySelector(":scope > .pv-snip-hint")?.remove();
  }, true);
  document.addEventListener("pointerup", (e) => {
    if (!snipping || !drag) return;
    const d = drag; drag = null;
    e.preventDefault(); e.stopPropagation();
    let box = d.box;
    if (!d.moved) {
      const hit = visualAt(d.page, ...d.start);
      if (!hit) return;
      box = hit.box;
    } else if (box[2] - box[0] < 0.02 || box[3] - box[1] < 0.012) { clearChoice(); return; }
    choose(d.node, d.page, box);
  }, true);
  document.addEventListener("click", (e) => {
    const node = pageOf(e.target);
    if (!node) return;
    if (snipping) { e.preventDefault(); e.stopPropagation(); return; }
    // 选择模式：单击图、表、公式（没有选中文字时）就选中它
    if (!pdfMain() || !ai() || !node.closest("#paper")) return;
    const sel = getSelection();
    if (sel && !sel.isCollapsed) return;
    const [x, y] = point(node, e), hit = visualAt(pageNum(node), x, y);
    if (hit) { e.preventDefault(); e.stopPropagation(); choose(node, pageNum(node), hit.box); }
  }, true);
  document.addEventListener("keydown", (e) => {
    if (e.isComposing || e.target.closest?.("input, textarea, [contenteditable]")) return;
    const open = bar.classList.contains("open") && chosen ? bar : pdfBar.classList.contains("open") && pdfSel ? pdfBar : null;
    if (e.key === "Escape") {
      if (open === bar) { e.stopPropagation(); clearChoice(); return; }
      if (snipping) { e.stopPropagation(); stopSnip(); }
      if (open === pdfBar) pdfBar.classList.remove("open");
      return;
    }
    // WhalePaper 的快捷键：E 解释、T 翻译、Enter 问 AI
    const act = { e: "explain", t: "translate", enter: "ask", h: "highlight", n: "note", q: "question" }[e.key.toLowerCase()];
    const dot = open === pdfBar && /^[1-4]$/.test(e.key) ? open.querySelectorAll('[data-pdf="highlight"]')[Number(e.key) - 1] : null;  // 1–4：四色划线
    if (!open || !(act || dot) || e.ctrlKey || e.metaKey || e.altKey) return;
    const button = dot || (act === "highlight" ? open.querySelector('[data-pdf="highlight"].on') : open.querySelector('[data-snip="' + act + '"], [data-pdf="' + act + '"]'));
    if (!button) return;
    e.preventDefault(); e.stopImmediatePropagation();
    button.click();
  }, true);
  const follow = () => { if (chosen) place(bar, chosen.node.querySelector(":scope > .pv-snip-box")); };
  scroller()?.addEventListener("scroll", follow, { passive: true });
  addEventListener("scroll", follow, { passive: true });

  function place(el, target) {
    if (!target) return;
    const r = target.getBoundingClientRect(), w = el.offsetWidth, h = el.offsetHeight;
    const x = Math.min(innerWidth - w - 8, Math.max(8, r.left + r.width / 2 - w / 2));
    const below = r.bottom + 8, y = below + h < innerHeight - 8 ? below : Math.max(56, r.top - h - 8);
    el.style.left = x + "px"; el.style.top = Math.min(innerHeight - h - 8, y) + "px";
  }
  const key = (k) => '<kbd>' + k + '</kbd>';
  function showBar(boxEl) {
    bar.innerHTML = '<button type="button" data-snip="explain" class="primary" title="' + PR.t("解释（E）") + '">' + ICON.overview + PR.t("解释") + key("E") + "</button>" +
      '<button type="button" data-snip="translate" title="' + PR.t("翻译（T）") + '">' + PR.t("翻译") + key("T") + "</button>" +
      '<button type="button" data-snip="ask" title="' + PR.t("问 AI（Enter）") + '">' + ICON.chat + PR.t("提问…") + key("↵") + "</button>" +
      '<button type="button" data-snip="copy" title="' + PR.t("复制截图") + '">' + PR.t("复制") + "</button>" +
      '<button type="button" data-snip="cancel" class="x" title="' + PR.t("取消（Esc）") + '" aria-label="' + PR.t("取消") + '">×</button>';
    bar.classList.add("open");
    place(bar, boxEl);
  }
  bar.addEventListener("mousedown", (e) => e.preventDefault());
  bar.addEventListener("click", async (e) => {
    const act = e.target.closest("[data-snip]")?.dataset.snip;
    if (!act || !chosen) return;
    if (act === "cancel") return clearChoice();
    const { page, box } = chosen;
    bar.querySelectorAll("button").forEach(b => { b.disabled = true; });
    try {
      const image = await crop(page, box);
      if (act === "copy") {
        const blob = await (await fetch(image)).blob();
        await navigator.clipboard.write([new ClipboardItem({ [blob.type]: blob })]);
        PR.toast(PR.t("截图已复制")); clearChoice(); return;
      }
      const refs = blocksIn(page, box).map(anchor => ({ anchor, quote: "" }));
      clearChoice();
      if (act === "ask") await PR.chatAskImage({ image, refs, draft: "" });
      else await PR.chatAskImage({ image, refs, text: act === "translate" ? PROMPTS.regionTranslate(page) : PROMPTS.region(page) });
    } catch (err) {
      PR.toast(PR.t("截图失败：{msg}", { msg: err.message || String(err) }));
      bar.querySelectorAll("button").forEach(b => { b.disabled = false; });
    }
  });

  /* 从原图（约 2.4 倍渲染）裁出框选范围；太大的缩到 1600 像素宽以内，太长的转 JPEG */
  const fullImages = new Map();
  function loadFull(page) {
    const p = pageList()[page - 1];
    if (!p) return Promise.reject(Error(PR.t("找不到第 {page} 页", { page })));
    if (!fullImages.has(page)) fullImages.set(page, new Promise((resolve, reject) => {
      const img = new Image();
      img.decoding = "async";
      img.onload = () => resolve(img);
      img.onerror = () => { fullImages.delete(page); reject(Error(PR.t("原页图片加载失败"))); };
      img.src = PR.imageUrl(p.img);
    }));
    return fullImages.get(page);
  }
  async function crop(page, box) {
    const img = await loadFull(page);
    const W = img.naturalWidth, H = img.naturalHeight;
    const sx = Math.round(box[0] * W), sy = Math.round(box[1] * H);
    const sw = Math.max(8, Math.round((box[2] - box[0]) * W)), sh = Math.max(8, Math.round((box[3] - box[1]) * H));
    const scale = Math.min(1, 1600 / sw, 2400 / sh);
    const canvas = document.createElement("canvas");
    canvas.width = Math.round(sw * scale); canvas.height = Math.round(sh * scale);
    const ctx = canvas.getContext("2d");
    ctx.fillStyle = "#fff"; ctx.fillRect(0, 0, canvas.width, canvas.height);
    ctx.drawImage(img, sx, sy, sw, sh, 0, 0, canvas.width, canvas.height);
    const png = canvas.toDataURL("image/png");
    return png.length < 6 * 1024 * 1024 ? png : canvas.toDataURL("image/jpeg", 0.9);
  }

  /* ---------- PDF 原页文字层：选中即问 ---------- */
  const pdfBar = document.createElement("div");
  pdfBar.id = "pdfselbar"; pdfBar.className = "popover"; pdfBar.setAttribute("role", "toolbar");
  document.body.append(pdfBar);
  let pdfSel = null;
  function readPdfSelection() {
    const sel = getSelection();
    if (!sel || sel.isCollapsed || !sel.rangeCount) return null;
    const range = sel.getRangeAt(0), start = range.startContainer;
    const node = (start.nodeType === 1 ? start : start.parentElement)?.closest(PAGE_SEL);
    const text = (node && PR.pdfSelectionText?.(range, node)) || sel.toString().replace(/\s+/g, " ").trim();
    if (!node || !text) return null;
    const r = range.getBoundingClientRect(), pr = node.getBoundingClientRect();
    const box = [(r.left - pr.left) / pr.width, (r.top - pr.top) / pr.height, (r.right - pr.left) / pr.width, (r.bottom - pr.top) / pr.height];
    const page = pageNum(node);
    return { text: text.slice(0, 1200), page, box, rect: r, rects: PR.pdfSelectionRects ? PR.pdfSelectionRects(range, node) : [], anchor: blocksIn(page, box, 1)[0] };
  }
  document.addEventListener("mouseup", (e) => {
    if (snipping || e.target.closest?.("#pdfselbar")) return;
    setTimeout(() => {
      pdfSel = PR.store.mode === "server" ? readPdfSelection() : null;
      if (!pdfSel) { pdfBar.classList.remove("open"); return; }
      const color = (PR.prefs.penColors || {}).marker || "yellow";
      const notes = pdfSel.rects.length
        ? '<span class="dots pen-marker">' + PR.HL_COLORS.map(([c, name]) => '<button type="button" data-pdf="highlight" data-color="' + c + '" class="dot-' + c + (c === color ? " on" : "") + '" title="' + PR.t("{color}色荧光笔", { color: name }) + (c === color ? PR.t("（H）") : "") + '"></button>').join("") + "</span>" +
          '<button type="button" data-pdf="note" title="' + PR.t("写笔记（N）") + '">' + PR.icon("note", "sm") + PR.t("笔记") + key("N") + "</button>" +
          '<button type="button" data-pdf="question" title="' + PR.t("提问（Q）") + '">' + PR.icon("question", "sm") + PR.t("提问") + "</button>"
        : "";
      pdfBar.innerHTML = (ai() ? '<button type="button" data-pdf="explain" class="primary" title="' + PR.t("解释（E）") + '">' + ICON.overview + PR.t("解释") + key("E") + "</button>" : "") +
        notes +
        (ai() ? '<button type="button" data-pdf="translate" title="' + PR.t("翻译（T）") + '">' + PR.t("翻译") + key("T") + "</button>" +
          '<button type="button" data-pdf="ask" title="' + PR.t("问 AI（Enter）") + '">' + ICON.chat + PR.t("问 AI") + key("↵") + "</button>" : "") +
        '<button type="button" data-pdf="copy">' + PR.t("复制") + "</button>";
      pdfBar.classList.add("open");
      const r = pdfSel.rect, w = pdfBar.offsetWidth, h = pdfBar.offsetHeight;
      pdfBar.style.left = Math.min(innerWidth - w - 8, Math.max(8, r.left + r.width / 2 - w / 2)) + "px";
      pdfBar.style.top = (r.top - h - 8 < 56 ? r.bottom + 8 : r.top - h - 8) + "px";
    }, 10);
  });
  document.addEventListener("selectionchange", PR.debounce(() => { const s = getSelection(); if (!s || s.isCollapsed) pdfBar.classList.remove("open"); }, 150));
  pdfBar.addEventListener("mousedown", (e) => e.preventDefault());
  pdfBar.addEventListener("click", (e) => {
    const btn = e.target.closest("[data-pdf]"), act = btn?.dataset.pdf;
    if (!act || !pdfSel) return;
    const chosen = pdfSel, { text, page, box } = chosen;
    pdfSel = null; pdfBar.classList.remove("open");
    if (act === "copy") { navigator.clipboard.writeText(text).then(() => PR.toast(PR.t("已复制"))); return; }
    getSelection().removeAllRanges();
    if (act === "highlight" || act === "note" || act === "question") return void PR.addPdfNote(chosen, act, btn.dataset.color);
    // 只有原页的论文：引用记成“第 N 页 + 选中的话”，AI 会拿到这一页的全文
    const refs = pdfMain() ? [{ anchor: "orig-" + page, quote: text }] : blocksIn(page, box, 2).map(anchor => ({ anchor, quote: "" }));
    if (act === "explain") return PR.chatQuick(PROMPTS.pdfText(text), refs.length ? refs : null);
    if (act === "translate") return PR.chatQuick(PROMPTS.pdfTranslate(text), refs.length ? refs : null);
    PR.chatAsk({ refs, draft: pdfMain() ? "" : PR.t("「{text}」", { text }) + "\n" });
  });

  /* ---------- 直接读 PDF：原版 PDF 当正文，顶栏给页码、缩放和选择 / 框选两种工具 ---------- */
  const ZOOM = { min: 60, max: 200, step: 10 };
  const zoomPercent = () => { const v = Number(PR.prefs.pdfZoom); return Number.isFinite(v) ? Math.max(ZOOM.min, Math.min(ZOOM.max, v)) : 100; };
  const tools = document.createElement("div");
  tools.className = "pdf-tools"; tools.setAttribute("role", "group"); tools.setAttribute("aria-label", PR.t("PDF 工具"));
  PR.$("#bar .view-seg")?.before(tools);
  let pageNow = 1, autoChat = false;
  function drawTools() {
    const total = pageList().length;
    tools.innerHTML = '<div class="seg tool-seg">' +
      '<button type="button" data-pdft="select" class="' + (snipping ? "" : "on") + '" title="' + PR.t("选择文字；单击图表、公式问 AI") + '">' + PR.t("选择") + "</button>" +
      '<button type="button" data-pdft="snip" class="' + (snipping ? "on" : "") + '" title="' + PR.t("拖出一块区域问 AI") + '">' + ICON.snip + PR.t("框选") + "</button></div>" +
      '<span class="pdf-page"><input data-pdft="page" inputmode="numeric" aria-label="' + PR.t("页码") + '" value="' + pageNow + '"><span>/ ' + total + "</span></span>" +
      '<span class="pdf-zoom"><button type="button" class="btn icon" data-pdft="out" title="' + PR.t("缩小") + '" aria-label="' + PR.t("缩小") + '">−</button>' +
      '<button type="button" class="btn" data-pdft="fit" title="' + PR.t("恢复默认大小") + '">' + zoomPercent() + "%</button>" +
      '<button type="button" class="btn icon" data-pdft="in" title="' + PR.t("放大") + '" aria-label="' + PR.t("放大") + '">+</button></span>';
  }
  function currentPage() {
    const line = PR.readingLine ? PR.readingLine() : 120;
    let n = 1;
    for (const page of PR.$$("#paper .orig-page")) {
      if (page.getBoundingClientRect().top > line) break;
      n = Number(page.id.slice(5)) || n;
    }
    return n;
  }
  function zoomTo(value) {
    value = Math.max(ZOOM.min, Math.min(ZOOM.max, Math.round(value / ZOOM.step) * ZOOM.step));
    const page = document.getElementById("orig-" + currentPage());
    const before = page?.getBoundingClientRect();
    const ratio = before && before.height ? (PR.readingLine() - before.top) / before.height : 0;
    PR.setPref("pdfZoom", value, true);
    if (page) { const r = page.getBoundingClientRect(); scrollBy(0, r.top + ratio * r.height - PR.readingLine()); }
    drawTools();
  }
  tools.addEventListener("click", (e) => {
    const t = e.target.closest("[data-pdft]")?.dataset.pdft;
    if (t === "select") { if (snipping) stopSnip(); }
    else if (t === "snip") { if (!snipping) PR.startSnip(); }
    else if (t === "in" || t === "out") zoomTo(zoomPercent() + (t === "in" ? ZOOM.step : -ZOOM.step));
    else if (t === "fit") zoomTo(100);
  });
  tools.addEventListener("keydown", (e) => {
    if (e.key !== "Enter" || !e.target.matches('[data-pdft="page"]')) return;
    const n = Math.max(1, Math.min(pageList().length, parseInt(e.target.value, 10) || pageNow));
    document.getElementById("orig-" + n)?.scrollIntoView({ block: "start" });
    e.target.blur();
  });
  addEventListener("scroll", () => {
    if (!pdfMain()) return;
    const n = currentPage();
    if (n === pageNow) return;
    pageNow = n;
    const input = tools.querySelector('[data-pdft="page"]');
    if (input && document.activeElement !== input) input.value = n;
  }, { passive: true });
  /* 翻页：j/k 和 [ ] 在直接读 PDF 时翻正文的原页（没有段落可跳，也没有第二份原页面板） */
  PR.pdfCurrentPage = currentPage;
  PR.pdfPageStep = function (d) {
    const n = Math.max(1, Math.min(pageList().length, currentPage() + d));
    document.getElementById("orig-" + n)?.scrollIntoView({ block: "start", behavior: "instant" });
    return n;
  };
  const zoomBy = (steps) => { zoomTo(zoomPercent() + steps * ZOOM.step); PR.toast(PR.t("PDF 缩放 {n}%", { n: zoomPercent() }), null, 900); };
  PR.pdfZoomTo = zoomTo;
  const PDF_KEYS = {
    next: () => PR.pdfPageStep(1), prev: () => PR.pdfPageStep(-1), pageNext: () => PR.pdfPageStep(1), pagePrev: () => PR.pdfPageStep(-1),
    fontUp: () => zoomBy(1), fontDown: () => zoomBy(-1), fontReset: () => zoomTo(100),
  };
  // 这些键在只有原页的论文里没有对象（段落、译文、第二份原页），不做事也不报“字号”之类的假提示
  const PDF_IDLE = new Set(["mode", "pages", "note", "question", "en", "edit", "redo", "page", "copy"]);
  /* keys.js 先问这里：返回 true / false 表示已处理（或这个键在原页上没有对象），undefined 交回普通处理 */
  PR.pdfMainAction = function (id) {
    if (!pdfMain()) return undefined;
    if (PDF_KEYS[id]) { PDF_KEYS[id](); return true; }
    if (PDF_IDLE.has(id)) return false;
    return undefined;
  };
  /* 帮助里的快捷键列表：直接读 PDF 时换成实际的效果 */
  PR.pdfKeyLabel = (id) => !pdfMain() ? undefined : PDF_IDLE.has(id) ? null :
    ({ next: PR.t("下一页"), prev: PR.t("上一页"), pageNext: PR.t("下一页"), pagePrev: PR.t("上一页"),
      fontUp: PR.t("放大 PDF"), fontDown: PR.t("缩小 PDF"), fontReset: PR.t("PDF 恢复 100%"), chat: PR.t("问 AI") })[id];
  /* Ctrl / ⌘ + 滚轮在原页上缩放 PDF，而不是缩放整个网页 */
  let wheelSum = 0, wheelAt = 0;
  document.addEventListener("wheel", (e) => {
    if (!pdfMain() || e.defaultPrevented || !(e.ctrlKey || e.metaKey) || e.altKey || !e.deltaY || !e.target.closest?.("#paper")) return;
    e.preventDefault();
    const now = performance.now();
    if (now - wheelAt > 180 || Math.sign(e.deltaY) !== Math.sign(wheelSum)) wheelSum = 0;
    wheelAt = now;
    wheelSum += e.deltaY * (e.deltaMode === 1 ? 16 : e.deltaMode === 2 ? innerHeight : 1);
    if (Math.abs(wheelSum) < 40) return;
    zoomTo(zoomPercent() + (wheelSum < 0 ? ZOOM.step : -ZOOM.step));
    wheelSum = 0;
  }, { passive: false });

  function syncPdfMain() {
    const on = pdfMain();
    document.body.classList.toggle("pdf-main", on);
    PR.syncDockFeatures?.();
    if (!on) return;
    drawTools();
    // 宽屏默认把 AI 对话停在右边，像 WhalePaper 一样边看 PDF 边问
    if (!autoChat && ai() && innerWidth >= 1180 && !document.body.classList.contains("side-open")) { autoChat = true; PR.toggleChat(true); }
    autoChat = true;
  }
  PR.on("rendered", syncPdfMain);
  PR.on("features", syncPdfMain);

  /* ---------- 界面字号：顶栏、工具栏、侧栏（对话 / 笔记）和浮动工具条一起缩放，正文字号另调 ---------- */
  const UI_RANGE = { min: 80, max: 130, step: 5 };
  const uiPercent = () => {
    const v = Number(PR.prefs.ui);
    return Number.isFinite(v) ? Math.max(UI_RANGE.min, Math.min(UI_RANGE.max, v)) : 100;
  };
  const applyBase = PR.applyPrefs;
  PR.applyPrefs = function () {
    const out = applyBase.apply(this, arguments);
    document.documentElement.style.setProperty("--ui-zoom", String(uiPercent() / 100));
    document.documentElement.style.setProperty("--pdf-zoom", String(zoomPercent() / 100));
    const fit = tools.querySelector('[data-pdft="fit"]');
    if (fit) fit.textContent = zoomPercent() + "%";
    return out;
  };
  document.documentElement.style.setProperty("--ui-zoom", String(uiPercent() / 100));
  document.documentElement.style.setProperty("--pdf-zoom", String(zoomPercent() / 100));
  const renderBase = PR.renderSettings;
  PR.renderSettings = function () {
    const out = renderBase.apply(this, arguments);
    PR.$("#settings #range-fs")?.closest(".type-slider")?.insertAdjacentHTML("beforebegin", PR.typeSlider("ui", PR.t("界面"), "%", uiPercent(), UI_RANGE));
    if (pdfMain()) {
      // 字号、版心、行距、字体、边注只管排版后的正文；原版 PDF 只有缩放
      ["#range-fs", "#range-measure", "#range-lh"].forEach((sel) => PR.$("#settings " + sel)?.closest(".type-slider")?.remove());
      PR.$("#settings .reading-font")?.closest(".row")?.remove();
      PR.$('#settings [data-p="margin"]')?.closest(".row")?.remove();
      PR.$("#settings #range-ui")?.closest(".type-slider")?.insertAdjacentHTML("afterend", PR.typeSlider("pdfZoom", PR.t("PDF 缩放"), "%", zoomPercent(), ZOOM));
    }
    return out;
  };

  drawRail();
})(window.PR);
