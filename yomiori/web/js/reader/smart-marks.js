/* AI 划重点：模型在原版 PDF 上提出要划的原话，先以虚线框预览，读者逐条或整批收下后才变成自己的划线。
   思路借自 PaperRead 的智慧标注（MIT，YuriyLin、LiangXiLin）：荧光笔标句子、下划线标词，四种颜色各有含义，三档密度。
   后端在 chat/smart_marks.py：按逐字坐标定位，找不到原话的建议直接丢掉，和已有划线重叠的不再提。
   界面在笔记面板的“划重点”页；收下的划线带 ai: {label, why}，笔记面板里能看到理由。 */
(function (PR) {
  "use strict";
  const S = PR.state;
  const PAGE_SEL = "#pageview .pv-page, #paper .orig-page .pdf-page-surface";
  const pageNum = (node) => node.dataset.n ? Number(node.dataset.n) : Number(node.closest(".orig-page")?.id.slice(5));
  let data = null, loading = false, pollT = null, form = PR.ls.get("yomiori-smart-form", { scope: "all", intensity: "standard", focus: "", from: 1, to: 1 });
  const pending = () => ((data && data.candidates) || []).filter((c) => c.status === "pending");
  const running = () => data && (data.state === "running" || data.state === "queued");

  /* 有原版 PDF、能问 AI 的论文才有这一页 */
  PR.smartMarksAvailable = () => PR.store.mode === "server" && PR.feature("chat") && !!(PR.canChat && PR.canChat()) &&
    !!S.paper && S.paper.meta?.source_type !== "web" && ((S.paper.meta || {}).pages || []).length > 0;

  async function load() {
    if (loading || !PR.smartMarksAvailable()) return;
    loading = true;
    try { data = await PR.api("/api/p/" + PR.pid + "/smart-marks"); }
    catch (e) { data = data || { state: "idle", candidates: [], error: e.message }; }
    finally { loading = false; }
    changed();
  }
  function changed() {
    clearTimeout(pollT);
    if (running()) pollT = setTimeout(load, 2000);
    drawCandidates();
    if (PR.notesPanelOpen && PR.notesPanelOpen()) PR.renderNotesPanel();
    PR.emit("smart-marks");
  }
  async function post(sub, body) {
    data = await PR.api("/api/p/" + PR.pid + "/smart-marks/" + sub, { method: "POST", body: body || {} });
    changed();
  }

  /* ---------- 收下 / 忽略 ---------- */
  function noteOf(c) {
    const note = { id: PR.uid("n"), kind: "highlight", color: c.color, quote: c.quote, body: "", created: PR.nowIso(),
      pdf: { page: c.page, rects: c.rects }, ai: { label: c.label, why: c.why || "" } };
    if (c.pen === "underline") note.style = "underline";
    return note;
  }
  async function accept(ids) {
    const list = pending().filter((c) => ids.includes(c.id));
    if (!list.length) return;
    list.forEach((c) => { PR.saveNote(noteOf(c)); c.status = "accepted"; });
    drawCandidates();
    try { await post("mark", { ids: list.map((c) => c.id), status: "accepted" }); } catch (e) { PR.toast(PR.esc(e.message)); }
    PR.toast(list.length > 1 ? PR.t("已收下 {n} 条划线", { n: list.length }) : PR.t("已收下这条划线"));
  }
  async function reject(ids) {
    pending().forEach((c) => { if (ids.includes(c.id)) c.status = "rejected"; });
    drawCandidates();
    try { await post("mark", { ids, status: "rejected" }); } catch (e) { PR.toast(PR.esc(e.message)); }
  }

  /* ---------- 原页上的虚线预览 ---------- */
  function drawCandidates() {
    const byPage = new Map();
    for (const c of pending()) (byPage.get(c.page) || byPage.set(c.page, []).get(c.page)).push(c);
    for (const node of PR.$$(PAGE_SEL)) {
      const list = byPage.get(pageNum(node)) || [];
      let layer = node.querySelector(":scope > .pdf-cand-layer");
      if (!list.length) { layer?.remove(); continue; }
      if (!layer) { layer = document.createElement("div"); layer.className = "pdf-cand-layer"; layer.setAttribute("aria-hidden", "true"); node.append(layer); }
      const html = list.map((c) => c.rects.map(([l, t, w, h]) =>
        '<i class="pdf-hl cand c-' + PR.esc(c.color) + (c.pen === "underline" ? " ul" : "") + '" data-cand="' + PR.esc(c.id) + '" style="left:' + l * 100 + "%;top:" + t * 100 + "%;width:" + w * 100 + "%;height:" + h * 100 + '%"></i>').join("")).join("");
      if (layer.dataset.html !== html) { layer.innerHTML = html; layer.dataset.html = html; }
    }
  }
  const redraw = PR.debounce(drawCandidates, 40);
  ["rendered", "dock", "pages-rendered"].forEach((ev) => PR.on(ev, () => setTimeout(redraw, 0)));
  new MutationObserver((records) => {
    if (data && pending().length && records.some((r) => [...r.addedNodes].some((x) => x.nodeType === 1 && (x.matches?.(".pdf-page-surface, .pv-page, .orig-page") || x.querySelector?.(".pdf-page-surface, .pv-page")))))
      redraw();
  }).observe(document.body, { childList: true, subtree: true });

  function candAt(node, e) {
    const r = node.getBoundingClientRect(), x = (e.clientX - r.left) / r.width, y = (e.clientY - r.top) / r.height, page = pageNum(node);
    return pending().find((c) => c.page === page && c.rects.some(([l, t, w, h]) => x >= l && x <= l + w && y >= t - .003 && y <= t + h + .003));
  }
  document.addEventListener("click", (e) => {
    if (!data || !pending().length || e.button !== 0 || document.body.classList.contains("pv-snipping") || PR.ink?.active) return;
    const node = e.target.closest?.(PAGE_SEL);
    const sel = getSelection();
    if (!node || (sel && !sel.isCollapsed)) return;
    const c = candAt(node, e);
    if (!c) return;
    e.preventDefault(); e.stopImmediatePropagation();
    menu(node.querySelector('.pdf-hl[data-cand="' + CSS.escape(c.id) + '"]') || node, c);
  }, true);

  function menu(mark, c) {
    PR.popover(mark, '<div class="hd">' + PR.t("AI 建议划线") + " · " + PR.esc(PR.t(c.label)) + "</div>" +
      (c.why ? '<p class="sm-why">' + PR.esc(c.why) + "</p>" : "") +
      '<div style="display:flex;gap:6px;flex-wrap:wrap"><button class="btn sm primary" data-smc="accept">' + PR.t("收下") + '</button><button class="btn sm line" data-smc="reject">' + PR.t("忽略") + "</button>" +
      '<button class="btn sm line" data-smc="list">' + PR.t("看全部建议") + "</button></div>", { sticky: true });
    PR.$("#popover").onclick = (ev) => {
      const b = ev.target.closest("[data-smc]");
      if (!b) return;
      PR.hidePopover();
      if (b.dataset.smc === "accept") accept([c.id]);
      else if (b.dataset.smc === "reject") reject([c.id]);
      else open(c.id);
    };
  }

  /* ---------- 笔记面板里的“划重点”页 ---------- */
  let focusId = null;
  function open(id) {
    focusId = id || null;
    PR.openNotesTab ? PR.openNotesTab("smart") : PR.openSide("notes");
    if (!data) load();
  }
  function jump(c) {
    if (!c) return;
    const sel = '.pdf-hl[data-cand="' + CSS.escape(c.id) + '"]';
    const mark = () => PR.$("#paper " + sel) || PR.$(sel);
    const flash = () => PR.$$(sel).forEach((m) => { m.classList.remove("flash"); void m.offsetWidth; m.classList.add("flash"); });
    if (mark()) { mark().scrollIntoView({ block: "center" }); flash(); return; }
    if (document.getElementById("orig-" + c.page)) PR.jumpTo("orig-" + c.page, { noFlash: true, instant: true });
    else if (PR.openPage) PR.openPage(c.page);
    setTimeout(() => { drawCandidates(); const m = mark(); if (m) { m.scrollIntoView({ block: "center" }); flash(); } }, 160);
  }
  function legendHtml() {
    const legend = (data && data.legend) || [];
    if (!legend.length) return "";
    const row = (pen, title) => '<div class="sm-legend-row"><b>' + title + "</b>" + legend.filter((l) => l.pen === pen).map((l) =>
      '<span class="sm-chip"><i class="sm-swatch c-' + l.color + (pen === "underline" ? " ul" : "") + '"></i>' + PR.esc(l.label) + "</span>").join("") + "</div>";
    return '<div class="sm-legend">' + row("highlight", PR.t("荧光笔 · 句子")) + row("underline", PR.t("下划线 · 词句")) + "</div>";
  }
  function formHtml() {
    const pages = ((S.paper.meta || {}).pages || []).length;
    const seg = (name, list) => '<div class="seg">' + list.map(([k, l]) => '<button type="button" data-smf-' + name + '="' + k + '" class="' + (form[name] === k ? "on" : "") + '">' + l + "</button>").join("") + "</div>";
    return '<div class="sm-form">' +
      '<label class="sm-field"><span>' + PR.t("范围") + "</span>" + seg("scope", [["all", PR.t("全文")], ["page", PR.t("当前页")], ["range", PR.t("指定页")]]) + "</label>" +
      (form.scope === "range" ? '<label class="sm-field"><span>' + PR.t("页码") + '</span><span class="sm-range"><input class="input" type="number" min="1" max="' + pages + '" data-smf-from value="' + Math.min(form.from || 1, pages) + '"> – <input class="input" type="number" min="1" max="' + pages + '" data-smf-to value="' + Math.min(Math.max(form.to || 1, form.from || 1), pages) + '"><small class="hint">' + PR.t("共 {n} 页", { n: pages }) + "</small></span></label>" : "") +
      '<label class="sm-field"><span>' + PR.t("密度") + "</span>" + seg("intensity", [["concise", PR.t("精简")], ["standard", PR.t("标准")], ["detailed", PR.t("详细")]]) + "</label>" +
      '<label class="sm-field"><span>' + PR.t("关注") + '</span><input class="input" data-smf-focus maxlength="300" placeholder="' + PR.t("选填，比如：实验设置、和 Transformer 的差别") + '" value="' + PR.esc(form.focus || "") + '"></label>' +
      legendHtml() +
      '<div class="sm-go"><span class="hint">' + PR.t("建议先以虚线显示在原页上，收下才变成你的划线。") + '</span><button class="btn primary sm" data-sm="start">' + PR.t("开始划重点") + "</button></div></div>";
  }
  PR.smartMarksPending = () => pending().length;
  PR.smartMarksHtml = function () {
    if (!data) { load(); return '<div class="np-smart"><p class="hint np-empty">' + PR.t("正在读取…") + "</p></div>"; }
    let h = '<div class="np-smart">';
    if (running()) {
      h += '<div class="sm-status"><span class="spin"></span><span>' + PR.t("模型在读第 {a}–{b} 页，已完成 {done}/{total} 段", { a: (data.pages || [])[0] || 1, b: (data.pages || [])[1] || 1, done: data.done || 0, total: data.total || 0 }) +
        (data.model ? " · " + PR.esc(data.model) : "") + '</span><span class="grow"></span><button class="btn sm line" data-sm="stop">' + PR.t("停止") + "</button></div>";
    } else {
      if (data.state === "error" && data.error) h += '<div class="sm-status err">' + PR.esc(PR.t("没划成：{msg}", { msg: data.error })) + "</div>";
      else if (data.message) h += '<div class="sm-status">' + PR.esc(data.message) + (data.error ? '<small class="hint"> ' + PR.esc(data.error) + "</small>" : "") + "</div>";
      h += formHtml();
    }
    const list = pending();
    if (list.length) {
      h += '<div class="sm-head"><b>' + PR.t("{n} 条建议", { n: list.length }) + '</b><span class="grow"></span><button class="btn sm primary" data-sm="accept-all">' + PR.t("全部收下") + '</button><button class="btn sm line" data-sm="reject-all">' + PR.t("全部忽略") + "</button></div>";
      let last = null;
      for (const c of list) {
        if (c.page !== last) { h += '<div class="np-sec">' + PR.t("第 {page} 页", { page: c.page }) + "</div>"; last = c.page; }
        h += '<div class="sm-card c-' + PR.esc(c.color) + (c.pen === "underline" ? " ul" : "") + (c.id === focusId ? " on" : "") + '" data-smc-id="' + PR.esc(c.id) + '" tabindex="0">' +
          '<div class="sm-lbl"><i class="sm-swatch c-' + PR.esc(c.color) + (c.pen === "underline" ? " ul" : "") + '"></i>' + PR.esc(PR.t(c.label)) + "</div>" +
          '<div class="quote" lang="en">' + PR.esc(c.quote) + "</div>" + (c.why ? '<div class="sm-why">' + PR.esc(c.why) + "</div>" : "") +
          '<div class="acts"><button data-smc-act="accept">' + PR.t("收下") + '</button><button data-smc-act="reject">' + PR.t("忽略") + "</button></div></div>";
      }
    } else if (!running() && (data.candidates || []).length) {
      h += '<p class="hint np-empty">' + PR.t("建议都处理完了。收下的划线在“批注”里。") + '</p><div class="sm-go"><span class="grow"></span><button class="btn sm line" data-sm="clear">' + PR.t("清空记录") + "</button></div>";
    }
    return h + "</div>";
  };

  function readForm(panel) {
    const from = panel.querySelector("[data-smf-from]"), to = panel.querySelector("[data-smf-to]"), focus = panel.querySelector("[data-smf-focus]");
    if (from) form.from = Number(from.value) || 1;
    if (to) form.to = Number(to.value) || form.from;
    if (focus) form.focus = focus.value;
    PR.ls.set("yomiori-smart-form", form);
  }
  async function start(panel) {
    readForm(panel);
    const total = ((S.paper.meta || {}).pages || []).length;
    let pages = null;
    if (form.scope === "page") { const n = (PR.pdfMain?.() ? PR.pdfCurrentPage?.() : null) || (PR.blockById[PR.readingBlock?.()] || {}).page || 1; pages = [n, n]; }
    if (form.scope === "range") pages = [Math.max(1, Math.min(form.from, form.to)), Math.min(total, Math.max(form.from, form.to))];
    try { await post("start", { intensity: form.intensity, focus: form.focus, pages }); }
    catch (e) { PR.toast(PR.esc(PR.t("没开始：{msg}", { msg: e.message }))); }
  }
  const panelEl = () => PR.$("#notespanel");
  panelEl().addEventListener("click", (e) => {
    if (!e.target.closest(".np-smart")) return;
    const panel = panelEl();
    for (const name of ["scope", "intensity"]) {
      const b = e.target.closest("[data-smf-" + name + "]");
      if (b) { readForm(panel); form[name] = b.dataset["smf" + name[0].toUpperCase() + name.slice(1)]; PR.ls.set("yomiori-smart-form", form); return PR.renderNotesPanel(); }
    }
    const act = e.target.closest("[data-sm]");
    if (act) {
      const a = act.dataset.sm;
      if (a === "start") start(panel);
      if (a === "stop") post("stop").catch((err) => PR.toast(PR.esc(err.message)));
      if (a === "accept-all") accept(pending().map((c) => c.id));
      if (a === "reject-all") reject(pending().map((c) => c.id));
      if (a === "clear") post("mark", { clear: true }).catch((err) => PR.toast(PR.esc(err.message)));
      return;
    }
    const card = e.target.closest("[data-smc-id]");
    if (!card) return;
    const c = pending().find((x) => x.id === card.dataset.smcId);
    const b = e.target.closest("[data-smc-act]");
    if (b) { b.dataset.smcAct === "accept" ? accept([c.id]) : reject([c.id]); return; }
    focusId = c && c.id;
    panel.querySelectorAll(".sm-card.on").forEach((x) => x.classList.remove("on"));
    card.classList.add("on");
    jump(c);
  });
  panelEl().addEventListener("keydown", (e) => {
    const card = e.target.closest?.("[data-smc-id]");
    if (!card || (e.key !== "Enter" && e.key !== " ")) return;
    e.preventDefault();
    jump(pending().find((x) => x.id === card.dataset.smcId));
  });
  panelEl().addEventListener("change", (e) => { if (e.target.closest(".np-smart")) readForm(panelEl()); });

  PR.smartMarks = { open, reload: load };
  PR.on("rendered", () => { if (!data && PR.smartMarksAvailable()) load(); });
})(window.PR);
