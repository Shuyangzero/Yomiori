/* 导出笔记：勾选要哪些（我的笔记、划线、我的问题、AI 的回答和解释、论文笔记、问 AI 的对话），导出 Markdown。 */
(function (PR) {
  "use strict";
  const S = PR.state;
  const exportFilename = () => ((S.paper.meta || {}).short_zh || (S.paper.meta || {}).title_zh || PR.t("论文")).replace(/[\\/:*?"<>|]/g, "") + PR.t("-笔记.md");
  const KINDS = [
    ["paper", PR.t("论文笔记（整篇的感悟）")], ["note", PR.t("我的笔记")], ["highlight", PR.t("我的划线")], ["question", PR.t("我的问题")],
    ["ai", PR.t("AI 的回答和解释（页边）")], ["chat", PR.t("问 AI 的对话记录")], ["quote", PR.t("每条附上原文引用")],
  ];

  function counts() {
    const notes = PR.myNotes();
    return {
      paper: (S.reader.paper_note || {}).body ? 1 : 0,
      note: notes.filter((n) => n.kind === "note" || (n.kind !== "question" && n.kind !== "highlight")).length,
      highlight: notes.filter((n) => n.kind === "highlight").length,
      question: notes.filter((n) => n.kind === "question").length,
      ai: (S.discussion.entries || []).length,
    };
  }

  PR.openExport = function () {
    const c = counts();
    const saved = PR.ls.get("yomiori-export", { paper: true, note: true, highlight: true, question: true, ai: true, chat: false, quote: true });
    const body = '<div class="exp-opts">' +
      KINDS.map(([k, l]) => '<label><input type="checkbox" data-exp="' + k + '"' + (saved[k] ? " checked" : "") + ">" + l +
        (c[k] != null ? '<span class="n">' + PR.t("{n} 条", { n: c[k] }) + "</span>" : "") + "</label>").join("") +
      '</div>' + (online() ? obsidianHtml() : "");
    PR.openExportDialog({title:PR.t("导出笔记"), filename:exportFilename(), body, prepare});
    if (!online()) return;
    const box = PR.$("#readerDlg").querySelector(".exp-obsidian");
    if (box && box.addEventListener) box.addEventListener("click", obsidianClick);
    loadObsidian();
  };

  /* ---------- 写进 Obsidian 库（做法借自 PaperRead，见 export/obsidian.py） ---------- */
  let vault = { vault: "", folder: "Yomiori", is_vault: false };
  const online = () => !!PR.store && PR.store.mode === "server";
  function obsidianHtml() {
    return '<div class="exp-obsidian"><div class="exp-obsidian-hd"><b>Obsidian</b><span class="hint">' +
      PR.t("写进库里的一份笔记，再导出只更新自动生成的部分，你在 Obsidian 里写的内容会保留。") + "</span></div>" +
      '<div class="field"><span>' + PR.t("库") + '</span><div class="model-row"><input class="input" data-obs-vault readonly placeholder="' + PR.t("还没选") + '">' +
      '<button class="btn line" data-obs-pick>' + PR.t("选择…") + '</button></div></div>' +
      '<div class="field"><span>' + PR.t("库里的文件夹") + '</span><div class="model-row"><input class="input" data-obs-folder maxlength="120">' +
      '<button class="btn primary" data-obs-go>' + PR.t("写进 Obsidian") + '</button></div></div><p class="hint" data-obs-msg></p></div>';
  }
  function showVault(dlg) {
    const input = dlg.querySelector("[data-obs-vault]"), folder = dlg.querySelector("[data-obs-folder]"), msg = dlg.querySelector("[data-obs-msg]");
    if (!input) return;
    input.value = input.title = vault.vault || "";
    if (folder && !folder.value) folder.value = vault.folder || "Yomiori";
    if (msg) msg.textContent = vault.vault && !vault.is_vault ? PR.t("这个文件夹里没有 .obsidian，可能不是 Obsidian 库；照样可以写进去。") : "";
  }
  async function loadObsidian() {
    try { vault = await PR.api("/api/p/" + PR.pid + "/obsidian", { method: "POST", body: { check: true } }); } catch (e) { /* 没记住过库 */ }
    showVault(PR.$("#readerDlg"));
  }
  async function obsidianClick(e) {
    const dlg = PR.$("#readerDlg");
    if (e.target.closest("[data-obs-pick]")) {
      const path = await PR.pickFolder({ title: PR.t("选择 Obsidian 库（包含 .obsidian 的文件夹）") });
      if (path) { vault = { ...vault, vault: path, is_vault: true }; showVault(dlg); dlg.querySelector("[data-obs-msg]").textContent = ""; }
      return;
    }
    const go = e.target.closest("[data-obs-go]");
    if (!go || go.disabled) return;
    if (!vault.vault) { PR.toast(PR.t("先选一个 Obsidian 库")); return; }
    go.disabled = true;
    try {
      const blob = await prepare(dlg);
      const r = await PR.api("/api/p/" + PR.pid + "/obsidian", { method: "POST", body: {
        vault: vault.vault, folder: dlg.querySelector("[data-obs-folder]").value.trim() || "Yomiori",
        title: (S.paper.meta || {}).short_zh || (S.paper.meta || {}).title_zh || (S.paper.meta || {}).title_en || "", markdown: await blob.text() } });
      vault = { vault: r.vault, folder: r.folder, is_vault: r.is_vault };
      dlg.classList.remove("open");
      PR.toast(PR.esc((r.created ? PR.t("已写进 Obsidian：{path}", { path: r.relative }) : PR.t("已更新 Obsidian 里的笔记：{path}", { path: r.relative }))),
        r.is_vault ? { label: PR.t("在 Obsidian 打开"), fn: () => PR.api("/api/p/" + PR.pid + "/obsidian", { method: "POST", body: { open: r.uri } }).catch((err) => PR.toast(PR.esc(err.message))) } : null, 6000);
    } catch (err) { PR.toast(PR.esc(PR.t("没写进 Obsidian：{msg}", { msg: err.message }))); }
    finally { go.disabled = false; }
  }

  async function prepare(dlg) {
      const pick = {};
      PR.$$("[data-exp]", dlg).forEach((i) => (pick[i.dataset.exp] = i.checked));
      PR.ls.set("yomiori-export", pick);
      let chat = [];
      if (pick.chat) {
        let data = S.chat || {};
        if (PR.store.mode === "server") {
          data = await PR.api("/api/p/" + PR.pid + "/chat");
        }
        chat = data.threads ? data.threads.flatMap((t) => t.messages || []) : data.messages || [];
      }
      const text = PR.notesMarkdown(pick, chat);
      return new Blob([text], {type:"text/markdown;charset=utf-8"});
  }
})(window.PR);
