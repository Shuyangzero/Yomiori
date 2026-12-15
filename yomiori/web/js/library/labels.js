/* 标签：和分类分开的另一套。
   - 分类（论文的 tags）是按主题放的文件夹，有层级，侧栏里是一棵树。
   - 标签（论文的 labels）是平的短词，用来标记文献类型、期刊分区、“待补全文”这类和主题无关的属性。一篇论文可以有好几个标签。
   侧栏“标签”一组列出全部标签和篇数，点一下筛选；右键或“⋯”可以改名、删除；把论文拖上去就加上这个标签。
   列表行上分类是文件夹样子的灰色小块，标签是带“#”的描边小块；详情里可以加、删标签。 */
(function (PR) {
  "use strict";
  const L = PR.lib;
  const MAX = 40;
  L.label = null;

  const clean = (s) => String(s || "").replace(/\s+/g, " ").trim().slice(0, MAX);
  L.hasLabel = (i, l) => (i.labels || []).includes(l);
  /* 全部标签，篇数多的在前，一样多按名字 */
  L.labels = function () {
    const n = new Map();
    (L.side.labels || []).forEach((l) => n.set(l, 0));  // 新建了还没给论文用上的标签
    L.items.forEach((i) => (i.labels || []).forEach((l) => n.set(l, (n.get(l) || 0) + 1)));
    return Array.from(n.keys()).sort((a, b) => n.get(b) - n.get(a) || a.localeCompare(b, "zh"));
  };
  const count = (l) => L.items.filter((i) => L.hasLabel(i, l)).length;

  /* 颜色：每个标签一种颜色（同一套色板，红绕到粉，最后是灰），存在侧栏设置 labelColors 里。
     新出现的标签拿现有标签用得最少的颜色（灰留到最后），分了就记下，不会再变。 */
  L.LABEL_COLORS = ["#e53935", "#f4511e", "#fb8c00", "#a1662f", "#e0a91b", "#e6c619", "#9cba21", "#2fa84f",
    "#22b8a8", "#3b82f6", "#6470f0", "#8b5cf6", "#b04de8", "#d93ccf", "#ec4899", "#94a3b8"];
  const hash = (s) => Array.from(s).reduce((h, ch) => (h * 31 + ch.codePointAt(0)) >>> 0, 7);
  L.labelColor = (l) => L.side.labelColors[l] || L.LABEL_COLORS[hash(l) % (L.LABEL_COLORS.length - 1)];
  const SPREAD = [9, 2, 7, 11, 0, 8, 14, 4, 10, 3, 6, 13, 1, 5, 12, 15];  // 挨着的标签颜色隔得开：蓝、橙、绿、紫、红、青、粉、金……
  function fillColors(all) {
    const c = L.side.labelColors, missing = all.filter((l) => !c[l]);
    if (!missing.length) return;
    const used = {};
    all.forEach((l) => { if (c[l]) used[c[l]] = (used[c[l]] || 0) + 1; });
    const grey = L.LABEL_COLORS.length - 1;
    missing.forEach((l) => {
      const pick = SPREAD.map((k) => [L.LABEL_COLORS[k], (used[L.LABEL_COLORS[k]] || 0) * 2 + (k === grey ? 1 : 0)]).sort((a, b) => a[1] - b[1])[0][0];  // sort 是稳定的，一样少就按 SPREAD 的先后
      c[l] = pick; used[pick] = (used[pick] || 0) + 1;
    });
    if (L.sidePrefsLoaded) L.saveSide();  // 服务器上的偏好还没到时先不存，免得盖掉别处挑过的颜色
  }
  const cvar = (l) => ' style="--c:' + PR.esc(L.labelColor(l)) + '"';
  function setColor(l, c) { L.side.labelColors[l] = c; L.saveSide(); L.render(); }
  function moveColor(from, to) {
    const c = L.side.labelColors;
    if (from in c) { if (to) c[to] = c[from]; delete c[from]; L.saveSide(); }
  }

  const setLabels = (its, fn) => {
    const changes = its.map((i) => [i, fn(i.labels || [])]).filter(([i, v]) => v.join("\n") !== (i.labels || []).join("\n"));
    if (changes.length) L.patchMany(changes.map(([i, labels]) => [i.id, { labels }]));
    return changes.length;
  };
  L.addLabel = (its, l) => { l = clean(l); return l ? setLabels(its, (v) => (v.includes(l) ? v : v.concat(l))) : 0; };
  L.removeLabel = (its, l) => setLabels(its, (v) => v.filter((x) => x !== l));
  L.toggleLabel = (id, l) => { const i = L.byId(id); if (i) (L.hasLabel(i, l) ? L.removeLabel : L.addLabel)([i], l); };

  async function askLabel(title) {
    return clean(await PR.promptText({ title, placeholder: PR.t("标签名，比如“期刊论文”“待补全文”"), ok: PR.t("确定"), max: MAX }));
  }
  /* 给几篇论文加标签的菜单：已有标签（全都有的打 ✓，点了是去掉）+ 新标签 */
  L.labelMenu = function (its, at) {
    const all = L.labels();
    PR.menu(at, all.map((l) => {
      const has = its.every((i) => L.hasLabel(i, l));
      return { label: l, icon: "tag", kbd: has ? "✓" : "", fn: () => (has ? L.removeLabel(its, l) : L.addLabel(its, l)) };
    }).concat(all.length ? ["-"] : [], { label: PR.t("新标签…"), icon: "plus", fn: async () => { const l = await askLabel(PR.t("新标签")); if (l) L.addLabel(its, l); } }));
  };

  /* 新建标签（侧栏“标签”标题上的 ＋）：先记在侧栏设置里，篇数为 0 也列出来；拖着论文放上来就直接给它加上 */
  L.newLabel = async function (its) {
    const l = await askLabel(PR.t("新建标签"));
    if (!l) return;
    if (!L.side.labels.includes(l)) { L.side.labels.push(l); L.saveSide(); }
    if (its && its.length) {
      L.addLabel(its, l);
      PR.toast(its.length > 1 ? PR.t("{n} 篇已加标签“{name}”", { n: its.length, name: PR.esc(l) }) : PR.t("已加标签“{name}”", { name: PR.esc(l) }));
    } else {
      L.render();
      PR.toast(PR.t("已新建标签“{name}”，把论文拖上去就能加上", { name: PR.esc(l) }));
    }
  };
  const forgetLabel = (from, to) => {
    const at = L.side.labels.indexOf(from);
    if (at < 0) return;
    if (to && !L.side.labels.includes(to)) L.side.labels[at] = to; else L.side.labels.splice(at, 1);
    L.saveSide();
  };

  async function renameLabel(from) {
    const to = clean(await PR.promptText({ title: PR.t("标签改名"), value: from, ok: PR.t("改名"), max: MAX }));
    if (!to || to === from) return;
    if (L.label === from) L.label = to;
    if (!L.labels().includes(to)) moveColor(from, to);  // 改成已有的标签就合并，用那个标签的颜色
    forgetLabel(from, to);
    setLabels(L.items.filter((i) => L.hasLabel(i, from)), (v) => Array.from(new Set(v.map((x) => (x === from ? to : x)))));
  }
  async function deleteLabel(l, at) {
    const n = count(l);
    if (!(await PR.confirm({ title: PR.t("删除标签“{name}”？", { name: l }), body: PR.t("{n} 篇论文会去掉这个标签，论文本身不受影响。", { n }), ok: PR.t("删除"), danger: true, at }))) return;
    if (L.label === l) L.label = null;
    moveColor(l, null);
    forgetLabel(l, null);
    L.removeLabel(L.items.filter((i) => L.hasLabel(i, l)), l);
  }

  /* ---------- 画面 ---------- */
  const more = '<span class="more" data-more title="' + PR.t("更多") + '">' + PR.icon("more", "sm") + "</span>";
  L.labelSideHtml = function () {
    const all = L.labels();
    fillColors(all);
    return '<h3>' + PR.t("标签") + '<span class="h-acts"><button class="h-add" data-label-rules title="' + PR.t("自动加标签的规则") + '">' + PR.icon("gear", "sm") + '</button><button class="h-add" data-label-add title="' + PR.t("新建标签（也可以把论文拖到这里）") + '">' + PR.icon("plus", "sm") + "</button></span></h3>" +
      '<div class="sgroup labels">' + (all.length ? "" : '<button class="srow hint-row" data-label-add>' + PR.icon("plus", "sm") + '<span class="t">' + PR.t("新建标签，把论文拖进来") + "</span></button>") + all.map((l) =>
      '<div class="srow label' + (L.label === l ? " on" : "") + '" data-label="' + PR.esc(l) + '" title="' + PR.esc(l) + '"' + cvar(l) + ">" + PR.icon("tag", "sm") +
      '<span class="t">' + PR.esc(l) + '</span><span class="n">' + count(l) + "</span>" + more + "</div>").join("") + "</div>" +
      (L.keywordSideHtml ? L.keywordSideHtml() : "");  // 关键词（keywords.js）：在标签下面，单独折叠
  };
  L.labelChips = (i) => (i.labels || []).map((l) => '<span class="chip lab"' + cvar(l) + ">" + PR.esc(l) + "</span>").join("");
  /* 详情里的标签：已有的带 ×，后面一个“＋ 标签” */
  L.labelEditor = (i) => '<div class="labels">' + (i.labels || []).map((l) =>
    '<span class="labchip"' + cvar(l) + ">" + PR.esc(l) + '<button data-labdel="' + PR.esc(l) + '" title="' + PR.t("去掉这个标签") + '">' + PR.icon("x", "sm") + "</button></span>").join("") +
    '<button class="labchip add" data-labadd>' + PR.icon("plus", "sm") + PR.t("标签") + "</button></div>";

  /* ---------- 事件 ---------- */
  const side = PR.$("#side");
  side.addEventListener("click", (e) => {
    if (e.target.closest("[data-label-rules]")) { e.stopPropagation(); return L.openRules(); }
    if (e.target.closest("[data-label-add]")) { e.stopPropagation(); return L.newLabel(); }
    const row = e.target.closest(".srow[data-label]");
    if (!row) return;
    e.stopPropagation();
    const l = row.dataset.label;
    if (e.target.closest("[data-more]")) return labelRowMenu(l, e.target.closest("[data-more]"));
    L.label = L.label === l ? null : l;
    L.tag = null; L.keyword = null; L.view = "all";
    L.render();
  }, true);
  side.addEventListener("contextmenu", (e) => {
    const row = e.target.closest(".srow[data-label]");
    if (!row) return;
    e.preventDefault(); e.stopPropagation();
    labelRowMenu(row.dataset.label, { x: e.clientX, y: e.clientY });
  }, true);
  function labelRowMenu(l, at) {
    PR.menu(at, [
      { swatches: L.LABEL_COLORS, on: L.labelColor(l), fn: (c) => c && setColor(l, c) },
      "-",
      { label: PR.t("改名"), icon: "edit", fn: () => renameLabel(l) },
      { label: PR.t("批量操作有这个标签的论文"), icon: "check", fn: () => { L.label = l; L.tag = null; L.view = "all"; L.startPick(L.filtered().map((i) => i.id)); } },
      "-",
      { label: PR.t("删除标签"), icon: "trash", fn: () => deleteLabel(l, at) },
    ]);
  }

  const detail = PR.$("#detail");
  detail.addEventListener("click", async (e) => {
    const i = L.byId(L.selected);
    if (!i) return;
    const del = e.target.closest("[data-labdel]");
    if (del) { e.stopPropagation(); return L.removeLabel([i], del.dataset.labdel); }
    const add = e.target.closest("[data-labadd]");
    if (add) { e.stopPropagation(); L.labelMenu([i], add); }
  });
})(window.PR);
