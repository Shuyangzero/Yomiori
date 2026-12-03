/* Figures use their existing paper reference. The map reads the same note as the editor. */
(function (PR) {
  "use strict";
  let map, lastBody;
  function drawMap(node) {
    const text = PR.paperNoteEditor.getBody() ?? PR.state.reader.paper_note?.body ?? "";
    if (map && lastBody === text) return;
    lastBody = text;
    if (!map) {
      node.innerHTML = '<p class="hint"></p><svg class="dock-map" aria-label="' + PR.t("思维导图") + '"></svg>';
      node.firstElementChild.textContent = PR.t("在论文笔记里写下标题和内容，思维导图会自动出现在这里。");
      map = PR.noteLibraries.Markmap.create(node.querySelector("svg"), { duration: 0, maxWidth: 220 });
      new ResizeObserver(() => { if (node.clientHeight && lastBody?.trim()) map.fit(); }).observe(node);
    }
    node.querySelector("p").hidden = !!text.trim();
    node.querySelector("svg").style.display = text.trim() ? "" : "none";
    if (!text.trim()) return;
    let doc = PR.paperNoteEditor.documentForMap(text);
    if (!doc) {
      const editor = PR.noteLibraries.createEditor({ element: document.createElement("div"), content: text,
        onChange() {}, onSelection() {}, onMathClick() {} });
      doc = editor.getJSON(); editor.destroy();
    }
    const meta = PR.state.paper.meta;
    const tree = PR.noteLibraries.toMindMap(doc, meta.short_zh || meta.title_zh || meta.title_en || PR.t("论文笔记"));
    map.setData(tree).then(() => { if (lastBody === text && node.clientHeight) map.fit(); });
  }
  const lastFigure = new WeakMap();
  function drawFigure(block, node, lazy = false) {
    if (!block) { lastFigure.delete(node); node.textContent = PR.t("图表已变化或移除"); return; }
    const mode = PR.readingView(), translated = mode !== "original" && PR.hasTranslatedFigure(block) ? PR.imageUrl(block.translated_image.src) : "";
    const markup = PR.media.html(PR.media.reference(block));
    const zh = PR.textFor(block.id + "#caption") || block.caption_zh, en = block.caption_en;
    const labels = mode === "both" ? (PR.originalFirst() ? [en, zh] : [zh, en]) : [mode === "original" ? en || zh : zh || en];
    const captionText = [...new Set(labels.filter(Boolean))].join("\n");
    const signature = JSON.stringify([markup, mode, translated, PR.originalFirst(), captionText]);
    if (lastFigure.get(node) === signature) return;
    const shell = document.createElement("div");
    shell.innerHTML = markup;
    const original = shell.querySelector("img");
    if (original && lazy) original.loading = "lazy";
    if (original && translated) {
      const image = original.cloneNode(); image.src = translated; image.alt = PR.t("译图");
      if (mode === "translation") original.replaceWith(image);
      else if (PR.originalFirst()) original.after(image); else original.before(image);
    }
    const caption = shell.querySelector(".media-caption");
    if (caption) caption.textContent = captionText;
    lastFigure.set(node, signature); node.replaceChildren(...shell.childNodes);
  }
  /* 直接读 PDF 的论文没有图表块：用本地服务按题注找出的每页图、表范围，从原页图上裁出来 */
  const pdfFigures = { pages: null, list: [], loading: false };
  const pdfOnly = () => !(PR.state.paper.blocks || []).length && (PR.state.paper.meta?.pages || []).length > 0 && PR.store.mode === "server" && !!PR.pid;
  async function loadPdfFigures(node) {
    const pages = PR.state.paper.meta.pages;
    if (pdfFigures.pages === pages || pdfFigures.loading) return;
    pdfFigures.loading = true; pdfFigures.list = [];
    let next = 0;
    const one = async () => {
      while (next < pages.length) {
        const p = pages[next++], n = p.n || next;
        try {
          const r = await fetch("/api/p/" + encodeURIComponent(PR.pid) + "/visual-regions?page=" + n);
          const d = r.ok ? await r.json() : { regions: [] };
          for (const g of d.regions || []) if ((g.kind === "figure" || g.kind === "table") && Array.isArray(g.box)) pdfFigures.list.push({ ...g, page: n, img: p.img, w: Number(p.w) || 612, h: Number(p.h) || 792 });
        } catch { /* 这一页找不到就跳过 */ }
        if (node.isConnected) drawPdfGallery(node);
      }
    };
    await Promise.all([one(), one(), one()]);
    pdfFigures.pages = pages; pdfFigures.loading = false;
    if (node.isConnected) drawPdfGallery(node);
  }
  const figLabel = (g) => g.kind === "table" ? (g.num ? PR.t("表 {n}", { n: g.num }) : PR.t("表")) : (g.num ? PR.t("图 {n}", { n: g.num }) : PR.t("图"));
  function drawPdfGallery(node) {
    const list = pdfFigures.list.slice().sort((a, b) => a.page - b.page || a.box[1] - b.box[1]);
    if (!list.length) {
      const hint = document.createElement("p"); hint.className = "hint";
      hint.textContent = pdfFigures.loading ? PR.t("正在从原页里找图表…") : PR.t("没有找到图表，可以在原页上用“框选”圈出来问 AI");
      node.replaceChildren(hint); return;
    }
    const html = list.map((g) => {
      const [x0, y0, x1, y1] = g.box, bw = Math.max(.01, x1 - x0), bh = Math.max(.01, y1 - y0);
      return '<article class="dock-gallery-entry pdf-fig" data-page="' + g.page + '"><h3>' + PR.esc(figLabel(g)) + '<span class="meta">' + PR.t("第 {page} 页", { page: g.page }) + "</span></h3>" +
        '<button type="button" class="pdf-crop" data-pdf-fig="' + g.page + '" title="' + PR.t("跳到原页") + '" style="aspect-ratio:' + (bw * g.w).toFixed(1) + " / " + (bh * g.h).toFixed(1) + '">' +
        '<img loading="lazy" alt="" src="' + PR.esc(PR.imageUrl(g.img)) + '" style="width:' + (100 / bw).toFixed(3) + "%;left:" + (-x0 / bw * 100).toFixed(3) + "%;top:" + (-y0 / bh * 100).toFixed(3) + '%"></button></article>';
    }).join("") + (pdfFigures.loading ? '<p class="hint">' + PR.t("正在从原页里找图表…") + "</p>" : "");
    if (node.dataset.pdfGallery !== html) { node.innerHTML = html; node.dataset.pdfGallery = html; }
  }
  document.addEventListener("click", (e) => {
    const b = e.target.closest?.("[data-pdf-fig]");
    if (b) PR.jumpTo("orig-" + b.dataset.pdfFig, { instant: true });
  });
  function drawGallery(node) {
    if (pdfOnly()) { drawPdfGallery(node); loadPdfFigures(node); return; }
    const blocks = PR.media.blocks();
    if (!blocks.length) {
      const hint = document.createElement("p"); hint.className = "hint"; hint.textContent = PR.t("没有找到图表");
      node.replaceChildren(hint); return;
    }
    const existing = new Map(Array.from(node.children, child => [child.dataset.id, child]));
    blocks.forEach((block, i) => {
      let entry = existing.get(block.id);
      if (!entry) {
        entry = document.createElement("article"); entry.className = "dock-gallery-entry"; entry.dataset.id = block.id;
        entry.append(document.createElement("h3"), document.createElement("div"));
      }
      existing.delete(block.id);
      if (entry !== node.children[i]) node.insertBefore(entry, node.children[i] || null);
      entry.firstElementChild.textContent = PR.media.label(block);
      drawFigure(block, entry.lastElementChild, true);
    });
    existing.forEach(entry => entry.remove());
  }
  PR.renderDockResource = (key, node) => key === "map" ? drawMap(node)
    : key === "gallery" ? drawGallery(node) : drawFigure(PR.blockById[key.slice(4)], node);
  const refresh = PR.debounce(() => PR.refreshDockResource(), 100);
  PR.on("reader", refresh); PR.on("remote", refresh); PR.on("rendered", refresh);
  document.addEventListener("input", e => { if (e.target.id === "paperNote") refresh(); });
})(window.PR);
