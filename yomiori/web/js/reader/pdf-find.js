/* 直接读 PDF 时的 Ctrl+F：搜每页抽出来的字（extract/page-NNN.chars.json），命中处按字的位置画在原页上。
   find.js 负责搜索框和上下翻；这里只管取字、找位置、画框和跳过去。 */
(function (PR) {
  "use strict";
  const S = PR.state;
  const MAX_HITS = 3000;
  const cache = new Map();

  /* 一页的字连成一串：空白并成一个空格，换行处补一个空格；map 记每个位置对应哪个字（补的空格是 -1） */
  function pageText(chars) {
    let text = "", prev = null;
    const map = [];
    for (let i = 0; i < chars.length; i++) {
      const row = chars[i];
      if (!Array.isArray(row) || typeof row[0] !== "string") continue;
      const ch = row[0];
      if (/^\s+$/.test(ch)) {
        if (text && !text.endsWith(" ")) { text += " "; map.push(i); }
        continue;
      }
      if (prev && !text.endsWith(" ")) {
        const h = Math.max(row[4] - row[2], prev[4] - prev[2]);
        if (Math.abs(row[2] - prev[2]) > h * .6) { text += " "; map.push(-1); }
      }
      for (const c of ch) { text += c; map.push(i); }
      prev = row;
    }
    return { text, map };
  }
  const norm = (s) => s.toLowerCase().replace(/\s+/g, " ").trim();
  function findIn(page, query) {
    const q = norm(query), out = [];
    if (!q) return out;
    const lower = page.text.toLowerCase();
    for (let pos = lower.indexOf(q); pos >= 0 && out.length < MAX_HITS; pos = lower.indexOf(q, pos + q.length)) out.push([pos, pos + q.length]);
    return out;
  }
  /* 一段字在页面上的几行框：[左, 上, 宽, 高]，都是相对页面宽高的比例 */
  function rectsFor(chars, map, start, end) {
    const lines = [];
    for (let k = start; k < end; k++) {
      const row = chars[map[k]];
      if (map[k] < 0 || !row || /^\s+$/.test(row[0])) continue;
      const [, x0, y0, x1, y1] = row;
      const line = lines.find((l) => Math.abs((l[1] + l[3]) / 2 - (y0 + y1) / 2) < Math.min(y1 - y0, l[3] - l[1]) * .6);
      if (line) { line[0] = Math.min(line[0], x0); line[1] = Math.min(line[1], y0); line[2] = Math.max(line[2], x1); line[3] = Math.max(line[3], y1); }
      else lines.push([x0, y0, x1, y1]);
    }
    return lines.map(([l, t, r, b]) => [l, t, r - l, b - t]);
  }

  async function load(page) {
    if (!cache.has(page.n)) {
      cache.set(page.n, fetch(PR.imageUrl("extract/page-" + String(page.n).padStart(3, "0") + ".chars.json") + "?selection=2")
        .then((r) => (r.ok ? r.json() : []))
        .then((chars) => { chars = Array.isArray(chars) ? chars : []; return { chars, ...pageText(chars) }; })
        .catch(() => { cache.delete(page.n); return { chars: [], text: "", map: [] }; }));
    }
    return cache.get(page.n);
  }

  let token = 0;
  /* 搜全部页：返回 [{page, rects}]，按页码和页内顺序 */
  async function search(query) {
    const mine = ++token;
    const pages = (S.paper.meta || {}).pages || [];
    if (!norm(query)) return [];
    const loaded = new Array(pages.length);
    let next = 0;
    const worker = async () => { while (next < pages.length) { const i = next++; loaded[i] = await load(pages[i]); } };
    await Promise.all(Array.from({ length: Math.min(6, pages.length) }, worker));
    if (mine !== token) return null;  // 输入又变了，这次的结果作废
    const hits = [];
    pages.forEach((p, i) => {
      const page = loaded[i];
      for (const [a, b] of findIn(page, query)) {
        if (hits.length >= MAX_HITS) return;
        const rects = rectsFor(page.chars, page.map, a, b);
        if (rects.length) hits.push({ page: p.n || i + 1, rects });
      }
    });
    return hits;
  }

  function paint(hits, active) {
    PR.$$("#paper .pdf-find-layer").forEach((l) => l.remove());
    const byPage = new Map();
    hits.forEach((h, i) => (byPage.get(h.page) || byPage.set(h.page, []).get(h.page)).push([h, i]));
    for (const [n, list] of byPage) {
      const surface = document.querySelector("#orig-" + n + " .pdf-page-surface") || document.getElementById("orig-" + n);
      if (!surface) continue;
      const layer = document.createElement("div");
      layer.className = "pdf-find-layer"; layer.setAttribute("aria-hidden", "true");
      layer.innerHTML = list.map(([h, i]) => h.rects.map(([l, t, w, hh]) => '<i class="pdf-find' + (i === active ? " on" : "") + '" data-hit="' + i +
        '" style="left:' + l * 100 + "%;top:" + t * 100 + "%;width:" + w * 100 + "%;height:" + hh * 100 + '%"></i>').join("")).join("");
      surface.append(layer);
    }
  }
  function jump(hit, index) {
    if (!hit) return;
    const mark = PR.$('#paper .pdf-find[data-hit="' + index + '"]');
    if (mark) mark.scrollIntoView({ block: "center", behavior: "instant" });
    else document.getElementById("orig-" + hit.page)?.scrollIntoView({ block: "start", behavior: "instant" });
  }
  const enabled = () => !!S.paper && !(S.paper.blocks || []).length && ((S.paper.meta || {}).pages || []).length > 0 && S.paper.meta?.source_type !== "web";
  PR.pdfFind = { enabled, search, paint, jump, clear: () => { token++; paint([], -1); }, pageText, findIn, rectsFor };
})(window.PR);
