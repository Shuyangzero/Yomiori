/* 关键词：每篇论文自己的关键词（论文的 keywords），和标签放在一起，但单独折叠，免得几百个关键词把标签挤下去。
   - 侧栏“标签”一组最下面一行“关键词”，默认收起；展开后列出全部关键词和篇数（多的在前），点一下筛选，再点取消。
   - 大小写不同算同一个关键词，显示第一次见到的写法。
   - 详情里标签下面一行是这篇的关键词：点关键词筛选，× 去掉，“＋ 关键词”加（几个用逗号或分号隔开）。 */
(function (PR) {
  "use strict";
  const L = PR.lib;
  const MAX = 60, PER_PAPER = 30, OPEN_KEY = "yomiori-lib-kw-open";
  L.keyword = null;
  let open = PR.ls.get(OPEN_KEY, false) === true;

  const clean = (s) => String(s || "").replace(/\s+/g, " ").trim().slice(0, MAX);
  const norm = (s) => String(s || "").toLowerCase();
  L.hasKeyword = (i, k) => (i.keywords || []).some((x) => norm(x) === norm(k));

  /* 全部关键词：[{name, n}]，篇数多的在前，一样多按名字 */
  L.keywords = function () {
    const m = new Map();
    L.items.forEach((i) => (i.keywords || []).forEach((k) => {
      const key = norm(k);
      if (!m.has(key)) m.set(key, { name: k, n: 0 });
      m.get(key).n++;
    }));
    return Array.from(m.values()).sort((a, b) => b.n - a.n || a.name.localeCompare(b.name, "zh"));
  };

  L.filterKeyword = (k) => {
    L.keyword = k && !(L.keyword && norm(L.keyword) === norm(k)) ? k : null;
    if (L.keyword && !open) { open = true; PR.ls.set(OPEN_KEY, true); }
    L.tag = null; L.label = null; L.view = "all";
    L.render();
  };

  const setKeywords = (i, kws) => {
    const seen = new Map();
    kws.map(clean).filter(Boolean).forEach((k) => { if (!seen.has(norm(k))) seen.set(norm(k), k); });
    const next = Array.from(seen.values()).slice(0, PER_PAPER);
    if (next.join("\n") !== (i.keywords || []).join("\n")) L.patchMany([[i.id, { keywords: next }]]);
  };
  async function addKeywords(i) {
    const raw = await PR.promptText({ title: PR.t("加关键词"), placeholder: PR.t("几个关键词用逗号或分号隔开"), ok: PR.t("确定"), max: 600 });
    if (raw) setKeywords(i, (i.keywords || []).concat(String(raw).split(/[,，;；、]/)));
  }

  /* ---------- 画面 ---------- */
  L.keywordSideHtml = function () {
    const all = L.keywords();
    if (!all.length) return "";
    const on = (k) => L.keyword && norm(L.keyword) === norm(k);
    return '<div class="sgroup keywords"><div class="srow kw-head" data-kw-toggle title="' + PR.t("展开 / 收起全部关键词") + '">' +
      '<span class="tw fold' + (open ? " open" : "") + '">' + PR.icon("chevron", "sm") + "</span>" + PR.icon("tag", "sm") +
      '<span class="t">' + PR.t("关键词") + '</span><span class="n">' + all.length + "</span></div>" +
      (open ? all.map((k) => '<div class="srow kw' + (on(k.name) ? " on" : "") + '" data-keyword="' + PR.esc(k.name) + '" title="' + PR.esc(k.name) + '">' +
        '<span class="t">' + PR.esc(k.name) + '</span><span class="n">' + k.n + "</span></div>").join("") : "") + "</div>";
  };
  /* 详情里的关键词：点了筛选，带 ×，后面一个“＋ 关键词” */
  L.keywordEditor = (i) => '<div class="labels kws">' + (i.keywords || []).map((k) =>
    '<span class="labchip kwchip"><button class="kw-go" data-kwgo="' + PR.esc(k) + '" title="' + PR.t("只看有这个关键词的论文") + '">' + PR.esc(k) + "</button>" +
    '<button data-kwdel="' + PR.esc(k) + '" title="' + PR.t("去掉这个关键词") + '">' + PR.icon("x", "sm") + "</button></span>").join("") +
    '<button class="labchip add" data-kwadd>' + PR.icon("plus", "sm") + PR.t("关键词") + "</button></div>";

  /* ---------- 事件 ---------- */
  PR.$("#side").addEventListener("click", (e) => {
    if (e.target.closest("[data-kw-toggle]")) {
      e.stopPropagation();
      open = !open; PR.ls.set(OPEN_KEY, open);
      return L.render();
    }
    const row = e.target.closest(".srow[data-keyword]");
    if (!row) return;
    e.stopPropagation();
    L.filterKeyword(row.dataset.keyword);
  }, true);

  PR.$("#detail").addEventListener("click", (e) => {
    const i = L.byId(L.selected);
    if (!i) return;
    const del = e.target.closest("[data-kwdel]");
    if (del) { e.stopPropagation(); return setKeywords(i, (i.keywords || []).filter((x) => x !== del.dataset.kwdel)); }
    const go = e.target.closest("[data-kwgo]");
    if (go) { e.stopPropagation(); return L.filterKeyword(go.dataset.kwgo); }
    if (e.target.closest("[data-kwadd]")) { e.stopPropagation(); addKeywords(i); }
  });
})(window.PR);
