/* 设置 → Zotero：两个方向的搬家都在这里，都带 PDF。
   迁入：打开已有的“从 Zotero 迁移”窗（bulk-import.js），PDF、分类、标签一起搬进来。
   推送：Zotero 开着就一键推进去（后端走 Zotero 的本地接口，分类、PDF、标签、论文笔记都带上）；
   没开就导出成文件夹，再到 Zotero 里“文件 → 导入”。 */
(function (PR) {
  "use strict";
  let pollT = 0, loading = false;
  const state = () => PR.settingsState;
  const redraw = () => { if (state().tab === "zotero" && PR.$("#settingsDlg").classList.contains("open")) PR.settingsRender(); };
  const count = () => (PR.lib && PR.lib.items ? PR.lib.items.length : 0);

  async function load(s) {
    if (loading) return;
    loading = true;
    try { s.zt = await PR.api("/api/zotero/push/status"); s.ztError = ""; }
    catch (e) { s.ztError = e.message; s.zt = s.zt || { state: "idle" }; }
    finally { loading = false; }
    redraw();
    clearTimeout(pollT);
    if (s.zt && s.zt.state === "running") pollT = setTimeout(() => load(s), 1500);
  }

  function btn(action, label, off, primary) {
    return '<button class="btn sm ' + (primary ? "accent" : "line") + '" data-zt="' + action + '"' + (off ? " disabled" : "") + ">" + PR.esc(label) + "</button>";
  }
  function card(icon, title, path, text, acts, cls) {
    return '<div class="cloud-card' + (cls ? " " + cls : "") + '"><div class="cloud-card-icon">' + PR.icon(icon) + '</div><div class="cloud-card-body"><b>' + PR.esc(title) + "</b>" +
      (path ? '<div class="cloud-path">' + PR.esc(path) + "</div>" : "") + (text ? '<span class="cloud-state">' + text + "</span>" : "") +
      '</div><div class="cloud-card-acts">' + acts + "</div></div>";
  }

  function result(z) {
    if (z.state === "running") return '<p class="cloud-progress" role="status"><span class="spin"></span> ' + PR.esc(z.phase || PR.t("正在推送…")) + "</p>";
    if (z.state === "error") return '<p class="bad" role="status">' + PR.esc(z.error || "") + "</p>";
    if (z.state !== "done") return "";
    const lines = z.sent
      ? [PR.t("已推送 {n} 篇（{p} 个 PDF）到 Zotero 的“{c}”分类。", { n: z.sent, p: z.pdfs, c: z.collection || "" })]
      : [PR.esc(z.message || PR.t("没有要推送的"))];
    if (z.sent && z.skipped) lines.push(PR.t("{n} 篇 Zotero 里已经有了，跳过。", { n: z.skipped }));
    if ((z.missing || []).length) lines.push(PR.t("{n} 篇的 PDF 找不到，只推了条目信息。", { n: z.missing.length }));
    return '<div class="cloud-result" role="status">' + lines.map((l) => "<p>" + l + "</p>").join("") + "</div>";
  }

  PR.settingsTabs.zotero = {
    render(s) {
      if (!s.zt && !loading) load(s);
      const z = s.zt || {}, running = z.state === "running", on = !!z.zotero_running, n = count();
      if (s.ztSkip === undefined) s.ztSkip = true;
      const data = (z.zotero_data || [])[0] || "";
      const pkg = s.ztPackage;
      return '<div class="cloud-settings zotero-settings">' +
        '<p class="set-lead">' + PR.t("和 Zotero 互相搬家：两个方向都连同 PDF、分类和标签一起搬，已经有的不会重复。") + "</p>" +
        (s.ztError ? '<p class="bad">' + PR.esc(s.ztError) + "</p>" : "") +

        '<h4 class="set-h">' + PR.t("从 Zotero 迁入") + "</h4>" +
        card("upload", PR.t("把 Zotero 文献库搬进 Yomiori"), data,
          data ? PR.esc(PR.t("找到了 Zotero 的数据文件夹。Zotero 开着也能搬，不会改动它的文件。")) : PR.esc(PR.t("没在默认位置找到 Zotero，下一步可以自己选数据文件夹。")),
          btn("in", PR.t("开始迁入…"), running, true)) +

        '<h4 class="set-h">' + PR.t("推送到 Zotero") + "</h4>" +
        card(on ? "check" : "x", on ? PR.t("Zotero 正在运行") : PR.t("没检测到正在运行的 Zotero"), "",
          PR.esc(on ? PR.t("一键把 {n} 篇连同 PDF 推进 Zotero，放在新建的“Yomiori 导入 日期”分类下，原来的分类结构保留在里面。", { n })
            : PR.t("打开 Zotero 桌面版（6 或 7）后点“重新检测”；不想开 Zotero，就导出成文件夹再手动导入。")),
          on ? btn("push", PR.t("推送全部"), running || !n, true) : btn("refresh", PR.t("重新检测"), running), on ? "" : "warn") +
        '<label class="zt-opt"><input type="checkbox" data-zt-opt="skip"' + (s.ztSkip ? " checked" : "") + (running ? " disabled" : "") + "> " +
        PR.t("跳过 Zotero 里已有的（DOI、arXiv 编号或标题相同）") + "</label>" +
        result(z) +
        card("folder", PR.t("导出成文件夹"), pkg ? pkg.path : "",
          PR.esc(pkg ? PR.t("已导出 {n} 篇、{p} 个 PDF。在 Zotero 里点“文件 → 导入”，选这个文件夹里的 Yomiori.rdf，勾选“导入文件”。", { n: pkg.papers, p: pkg.pdfs })
            : PR.t("不开 Zotero 也行：生成 Yomiori.rdf 和 files/ 文件夹（PDF 复制一份），在 Zotero 里“文件 → 导入”。")),
          btn("package", s.ztPacking ? PR.t("正在导出…") : PR.t("导出…"), running || s.ztPacking || !n), "ghost") +

        '<h4 class="set-h">' + PR.t("注意") + '</h4><ul class="cloud-notes"><li>' +
        PR.t("推送会放进 Zotero 左侧当前选中的文献库；选的是群组库，就进那个群组。") + "</li><li>" +
        PR.t("推过去的是原版 PDF、条目信息、分类、标签和论文笔记；译文、段落批注和问 AI 的记录留在 Yomiori。") + "</li><li>" +
        PR.t("PDF 很多时 Zotero 要复制一阵子，推送期间不要关掉 Zotero。") + "</li></ul></div>";
    },
    change(e, s) {
      if (e.target.dataset.ztOpt === "skip") { s.ztSkip = e.target.checked; return false; }
      return false;
    },
    async click(e, s) {
      const b = e.target.closest("[data-zt]");
      if (!b) return false;
      if (b.disabled) return true;
      const act = b.dataset.zt;
      try {
        if (act === "in") {
          PR.$("#settingsDlg").classList.remove("open");
          await PR.openZotero();
          return false;
        }
        if (act === "refresh") { await load(s); return false; }
        if (act === "push") {
          const n = count();
          if (!(await PR.confirm({ title: PR.t("把 {n} 篇推送到 Zotero？", { n }),
            body: PR.t("连同 PDF 一起放进 Zotero 新建的“Yomiori 导入”分类。Yomiori 这边什么都不改。"), ok: PR.t("推送") }))) return true;
          s.zt = await PR.api("/api/zotero/push/start", { method: "POST", body: { skip_existing: s.ztSkip } });
          redraw(); load(s);
          return false;
        }
        if (act === "package") {
          const path = await PR.pickFolder({ title: PR.t("选择导出到哪个文件夹") });
          if (!path) return true;
          s.ztPacking = true; redraw();
          try { s.ztPackage = await PR.api("/api/zotero/push/package", { method: "POST", body: { path } }); }
          finally { s.ztPacking = false; }
          return true;
        }
      } catch (err) {
        PR.toast(PR.esc(err.message), null, 8000);
        await load(s);
      }
      return true;
    },
  };
})(window.PR);
