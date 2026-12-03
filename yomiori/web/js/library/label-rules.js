/* 自动加标签的规则（侧栏“标签”标题上的齿轮）。
   像 Zotero 的条件检索：每条规则几行“字段 · 条件 · 值”，满足全部或任一，就给论文加上写好的标签。
   规则存在偏好 library.rules，后台在论文入库、抽完题录后跑（yomiori/library/rules.py）；这里还可以对已有论文跑一遍。 */
(function (PR) {
  "use strict";
  const L = PR.lib, t = PR.t, esc = PR.esc;
  const dlg = PR.$("#rulesDlg"), list = dlg.querySelector(".rules-list");
  let rules = [];

  const FIELDS = () => [["title", t("标题")], ["authors", t("作者")], ["venue", t("期刊 / 会议")], ["year", t("年份")], ["abstract", t("摘要")],
    ["doi", "DOI"], ["kind", t("文献类型")], ["source", t("入库方式")], ["category", t("分类")], ["label", t("标签")]];
  const OP_NAMES = () => ({ contains: t("包含"), not_contains: t("不包含"), is: t("是"), is_not: t("不是"), empty: t("为空"), not_empty: t("不为空"),
    gte: t("不早于"), lte: t("不晚于"), regex: t("匹配正则") });
  const OPS = { year: ["is", "is_not", "gte", "lte", "empty", "not_empty"], kind: ["is", "is_not"], source: ["is", "is_not"],
    category: ["is", "is_not", "contains", "not_contains", "empty", "not_empty"], label: ["is", "is_not", "contains", "not_contains", "empty", "not_empty"] };
  const TEXT_OPS = ["contains", "not_contains", "is", "is_not", "empty", "not_empty", "regex"];
  const CHOICES = () => ({
    kind: [["journal", t("期刊论文")], ["conference", t("会议论文")], ["preprint", t("预印本")], ["book", t("书和章节")]],
    source: [["search", t("发现论文里检索加入")], ["daily", t("每日更新")], ["doi", t("粘贴 DOI")], ["capture", t("取文浏览器")], ["import", t("导入 PDF / 链接")]],
  });
  const opsFor = (f) => OPS[f] || TEXT_OPS;
  const uid = () => Math.random().toString(36).slice(2, 10);
  const options = (pairs, on) => pairs.map(([v, name]) => '<option value="' + v + '"' + (v === on ? " selected" : "") + ">" + esc(name) + "</option>").join("");

  function condHtml(c, ri, ci) {
    const ops = opsFor(c.field);
    if (!ops.includes(c.op)) c.op = ops[0];
    const noValue = c.op === "empty" || c.op === "not_empty";
    let value = "";
    if (!noValue) {
      value = CHOICES()[c.field]
        ? '<select class="input" data-k="value">' + options(CHOICES()[c.field], c.value || (c.value = CHOICES()[c.field][0][0])) + "</select>"
        : '<input class="input" data-k="value" value="' + esc(c.value || "") + '"' + (c.field === "year" ? ' type="number" min="1900" max="2100"' : "")
          + (c.field === "label" ? ' list="rulesLabelList"' : "") + ' placeholder="' + esc(c.field === "year" ? "2025" : t("值")) + '">';
    }
    return '<div class="rule-cond" data-r="' + ri + '" data-c="' + ci + '">' +
      '<select class="input" data-k="field">' + options(FIELDS(), c.field) + "</select>" +
      '<select class="input" data-k="op">' + options(ops.map((o) => [o, OP_NAMES()[o]]), c.op) + "</select>" +
      (value || "<span></span>") +
      '<button type="button" class="btn icon sm" data-del-cond title="' + esc(t("删掉这个条件")) + '">' + PR.icon("x", "sm") + "</button></div>";
  }

  function ruleHtml(r, ri) {
    return '<section class="rule' + (r.enabled === false ? " off" : "") + '" data-r="' + ri + '">' +
      '<div class="rule-head"><input type="checkbox" data-k="enabled"' + (r.enabled === false ? "" : " checked") + ' title="' + esc(t("启用")) + '">' +
      '<input class="input" data-k="name" value="' + esc(r.name || "") + '" placeholder="' + esc(t("规则名（选填）")) + '">' +
      '<button type="button" class="btn icon sm" data-del-rule title="' + esc(t("删除规则")) + '">' + PR.icon("trash", "sm") + "</button></div>" +
      '<div class="rule-match">' + t("满足") + ' <select class="input" data-k="match">' + options([["all", t("全部条件")], ["any", t("任一条件")]], r.match || "all") + "</select></div>" +
      r.conditions.map((c, ci) => condHtml(c, ri, ci)).join("") +
      '<button type="button" class="btn line sm" data-add-cond>' + PR.icon("plus", "sm") + t("条件") + "</button>" +
      '<label class="rule-labels">' + t("就加标签") + ' <input class="input" data-k="labels" list="rulesLabelList" value="' + esc((r.labels || []).join(", ")) + '" placeholder="' + esc(t("几个标签用逗号隔开")) + '"></label>' +
      "</section>";
  }

  function render() {
    list.innerHTML = (rules.length ? rules.map(ruleHtml).join("") : '<p class="hint">' + t("还没有规则。点“新规则”，比如“文献类型 是 期刊论文”就加标签“期刊论文”。") + "</p>") +
      '<datalist id="rulesLabelList">' + L.labels().map((l) => '<option value="' + esc(l) + '">').join("") + "</datalist>";
  }

  const blank = () => ({ field: "kind", op: "is", value: "journal" });
  list.addEventListener("input", (e) => {
    const el = e.target, k = el.dataset.k, box = el.closest("[data-r]");
    if (!k || !box) return;
    const r = rules[+box.dataset.r];
    if (box.classList.contains("rule-cond")) {
      const c = r.conditions[+box.dataset.c];
      c[k] = el.value;
      if (k === "field") { c.op = opsFor(c.field)[0]; c.value = ""; render(); } else if (k === "op") render();
      return;
    }
    if (k === "enabled") { r.enabled = el.checked; box.classList.toggle("off", !el.checked); }
    else if (k === "labels") r.labels = el.value.split(/[,，;；]/).map((x) => x.trim()).filter(Boolean);
    else r[k] = el.value;
  });
  list.addEventListener("click", (e) => {
    const box = e.target.closest("[data-r]");
    if (!box) return;
    const r = rules[+box.dataset.r];
    if (e.target.closest("[data-del-cond]")) { r.conditions.splice(+box.dataset.c, 1); render(); }
    else if (e.target.closest("[data-add-cond]")) { r.conditions.push(blank()); render(); }
    else if (e.target.closest("[data-del-rule]")) { rules.splice(+box.dataset.r, 1); render(); }
  });

  const clean = () => rules.map((r) => ({ id: r.id || uid(), name: String(r.name || "").trim().slice(0, 60), enabled: r.enabled !== false,
    match: r.match === "any" ? "any" : "all", labels: (r.labels || []).map((x) => x.slice(0, 40)).slice(0, 10),
    conditions: r.conditions.map((c) => ({ field: c.field, op: c.op, value: c.op === "empty" || c.op === "not_empty" ? "" : String(c.value || "").trim().slice(0, 200) })) }));
  async function save(quiet) {
    const bad = rules.findIndex((r) => r.enabled !== false && (!r.conditions.length || !(r.labels || []).length));
    if (bad >= 0) { PR.toast(t("第 {n} 条规则要有至少一个条件和一个标签", { n: bad + 1 })); return false; }
    await PR.api("/api/prefs", { method: "POST", body: { library: { rules: clean() } } });
    if (!quiet) { PR.toast(t("已保存")); dlg.close(); }
    return true;
  }

  dlg.querySelector("[data-close]").innerHTML = PR.icon("x", "sm");
  dlg.querySelector("[data-close]").onclick = () => dlg.close();
  dlg.querySelector("[data-new]").onclick = () => { rules.push({ id: uid(), name: "", enabled: true, match: "all", conditions: [blank()], labels: [] }); render(); };
  dlg.querySelector("[data-save]").onclick = () => save(false).catch((e) => PR.toast(esc(e.message)));
  dlg.querySelector("[data-apply]").onclick = async (e) => {
    const btn = e.currentTarget;
    btn.disabled = true;
    try {
      if (!(await save(true))) return;
      const res = await PR.api("/api/rules/apply", { method: "POST", body: {} });
      PR.toast(res.changed ? t("{n} 篇论文加上了标签", { n: res.changed }) : t("没有论文需要加标签"));
      await L.load();
    } catch (err) { PR.toast(esc(err.message)); } finally { btn.disabled = false; }
  };

  L.openRules = async function () {
    try {
      const p = await PR.api("/api/prefs");
      rules = JSON.parse(JSON.stringify(((p.library || {}).rules) || [])).filter((r) => r && Array.isArray(r.conditions));
    } catch (e) { rules = []; }
    render();
    if (!dlg.open) dlg.showModal();
  };
})(window.PR);
