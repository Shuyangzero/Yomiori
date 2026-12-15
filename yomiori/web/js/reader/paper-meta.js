/* 阅读时改论文信息（标题、作者、年份、出处、链接、DOI）：点顶栏标题或正文标题旁的铅笔打开。
   存到 item.json 的 meta_override，和文献库详情里改的是同一份；留空就恢复成识别出的原始信息。 */
(function (PR) {
  "use strict";
  const S = PR.state;
  const dlg = PR.$("#readerDlg");
  let open = false;

  // PR.paperTitle 在 common/markup.js：显示标题优先，其次中文译名，再其次原文标题
  PR.syncPaperTitle = function () {
    const m = S.paper?.meta || {};
    const bar = PR.$(".bar-title");
    if (bar) bar.innerHTML = PR.titleHtml(m.display_title || m.short_zh || m.title_zh || m.title_en || "");
    document.title = (PR.paperTitle(m) || PR.t("论文")) + " · Yomiori";
  };

  // 字段名在用到时才翻译，界面语言切换后跟着变
  const FIELDS = () => [
    ["display_title", PR.t("显示标题"), PR.t("文献库和顶栏里显示的名字，留空则用论文标题")],
    ["title_zh", PR.t("译文标题"), ""],
    ["title_en", PR.t("原文标题"), ""],
    ["authors", PR.t("作者"), ""],
    ["affiliation", PR.t("机构"), ""],
    ["year", PR.t("年份"), ""],
    ["venue", PR.t("出处"), PR.t("期刊、会议或预印本")],
    ["url", PR.t("链接"), ""],
    ["doi", "DOI", PR.t("可粘贴 DOI 编号或 doi.org 链接")],
  ];
  const current = (k) => {
    const m = S.paper?.meta || {};
    if (k === "year") return String(m.year || (m.date || "").slice(0, 4) || "");
    if (k === "url") return m.url || (m.arxiv ? "https://arxiv.org/abs/" + m.arxiv : "");
    return String(m[k] || "");
  };

  PR.openPaperMeta = function () {
    if (PR.store.mode !== "server") return;
    open = true;
    dlg.querySelector(".dialog").innerHTML = '<form data-paper-meta><h2>' + PR.t("论文信息") + "</h2>" +
      '<div class="paper-meta-grid">' + FIELDS().map(([k, label, hint]) =>
        '<label class="field' + (k.startsWith("title") || k === "display_title" || k === "authors" ? " wide" : "") + '"><span>' + label + "</span>" +
        (k === "display_title" || k.startsWith("title")
          ? '<textarea class="input" rows="2" name="' + k + '" spellcheck="false"' + (hint ? ' placeholder="' + PR.esc(hint) + '"' : "") + ">" + PR.esc(current(k)) + "</textarea>"
          : '<input class="input" name="' + k + '" value="' + PR.esc(current(k)) + '" spellcheck="false"' + (hint ? ' placeholder="' + PR.esc(hint) + '"' : "") + ">") +
        "</label>").join("") + "</div>" +
      '<p class="hint">' + PR.t("和文献库详情里改的是同一份；清空某一项会恢复成识别出的原始信息。") + "</p>" +
      '<div class="actions"><button type="button" class="btn" data-meta-cancel>' + PR.t("取消") + '</button><button type="submit" class="btn primary">' + PR.t("保存") + "</button></div></form>";
    dlg.classList.add("open");
    setTimeout(() => dlg.querySelector('[name="display_title"]').focus(), 30);
  };
  const close = () => { open = false; dlg.classList.remove("open"); };

  async function save(form) {
    const override = Object.assign({}, (S.item || {}).meta_override || {});
    let changed = false;
    for (const [k] of FIELDS()) {
      let val = form.elements[k].value.replace(/\s*\n\s*/g, " ").trim();
      if (k === "doi") {
        val = PR.normalizeDoi ? PR.normalizeDoi(val) : val;
        if (val && !/^10\.\d{4,9}\/[^\s{}]+$/.test(val)) { PR.toast(PR.t("DOI 格式不正确，请填写 10. 开头的编号或 doi.org 链接")); form.elements[k].focus(); return; }
      }
      if (val === current(k)) continue;
      override[k] = val;
      changed = true;
    }
    if (!changed) return close();
    const btn = form.querySelector('[type="submit"]');
    btn.disabled = true;
    try {
      await PR.api("/api/p/" + PR.pid + "/item", { method: "POST", body: { meta_override: override } });
    } catch (e) {
      btn.disabled = false;
      return PR.toast(PR.t("保存失败：{msg}", { msg: PR.esc(e.message) }));
    }
    S.item = Object.assign({}, S.item, { meta_override: override });
    // 清空的项要回到识别出的原始值：以载入时的原始 meta 为底重新叠一遍
    const base = Object.assign({}, S.paperMetaOriginal || S.paper.meta);
    for (const [k, v] of Object.entries(override)) if (v || k === "doi") base[k] = v;
    Object.keys(S.paper.meta).forEach((k) => { if (!(k in base)) delete S.paper.meta[k]; });
    Object.assign(S.paper.meta, base);
    close();
    PR.syncPaperTitle();
    PR.rerenderKeepingPlace ? PR.rerenderKeepingPlace() : PR.renderPaper();
    PR.toast(PR.t("论文信息已保存"));
  }

  dlg.addEventListener("submit", (e) => {
    const form = e.target.closest("[data-paper-meta]");
    if (!form) return;
    e.preventDefault();
    save(form);
  });
  dlg.addEventListener("click", (e) => {
    if (!open || !dlg.querySelector("[data-paper-meta]")) return;
    if (e.target.closest("[data-meta-cancel]") || e.target === dlg) close();
  });
  dlg.addEventListener("keydown", (e) => {
    if (!open || !dlg.querySelector("[data-paper-meta]")) return;
    if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); close(); }
    if (e.key === "Enter" && !e.shiftKey && !e.isComposing && e.target.matches("textarea, input")) {
      e.preventDefault();
      dlg.querySelector("[data-paper-meta]").requestSubmit();
    }
  });

  // 顶栏标题、正文标题旁的铅笔：打开论文信息
  PR.$(".bar-titles").addEventListener("click", (e) => { if (e.target.closest(".bar-title")) PR.openPaperMeta(); });
  PR.$("#paper").addEventListener("click", (e) => { if (e.target.closest("[data-meta-edit]")) { e.preventDefault(); PR.openPaperMeta(); } });

  // 顶栏齿轮：打开完整设置（模型、阅读、云文献库、Zotero、快捷键），不用回文献库
  const gear = PR.$("#settingsBtn");
  if (gear) gear.innerHTML = PR.icon("gear");
})(window.PR);
