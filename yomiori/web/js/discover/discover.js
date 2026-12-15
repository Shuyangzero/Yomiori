/* 发现页：像 Google Scholar 那样检索；每天按主题自动收新论文；下不到 PDF 的交给取文浏览器，看到 PDF 就自动入库。 */
(function (PR) {
  "use strict";
  const $ = PR.$, esc = PR.esc, t = PR.t;
  const DOI = /\b10\.\d{4,9}\/\S+/i;
  let page = 1, lastQuery = null, state = null, editing = null, captureSeen = null, captureTimer = 0;

  /* ---------- 公共 ---------- */
  function readLink(id) { return "/read/" + encodeURIComponent(id); }
  function authors(r) {
    const names = (r.authors || []).slice(0, 4).join(", ");
    return names + ((r.authors || []).length > 4 || r.authors_more ? " …" : "");
  }
  async function boot() {
    const lib = await PR.api("/api/library");
    PR.token = lib.token;
    const cats = new Set();
    (lib.items || []).forEach((it) => (it.tags || []).forEach((c) => cats.add(c)));
    $("#categoryList").innerHTML = [...cats].sort().map((c) => '<option value="' + esc(c) + '">').join("");
    for (let h = 0; h < 24; h++) $("#hour").insertAdjacentHTML("beforeend", '<option value="' + h + '">' + String(h).padStart(2, "0") + ":00</option>");
    await loadState();
    const tab = new URLSearchParams(location.search).get("tab");
    if (tab) show(tab);
  }

  function show(tab) {
    document.querySelectorAll(".dv-tabs [data-tab]").forEach((b) => b.setAttribute("aria-selected", String(b.dataset.tab === tab)));
    $("#tab-search").hidden = tab !== "search";
    $("#tab-daily").hidden = tab !== "daily";
    history.replaceState(null, "", tab === "search" ? "/discover" : "/discover?tab=" + tab);
  }
  document.querySelectorAll(".dv-tabs [data-tab]").forEach((b) => { b.onclick = () => show(b.dataset.tab); });

  /* ---------- 检索 ---------- */
  function item(r) {
    const li = PR.el("li", { class: "dv-item" });
    const link = r.landing ? '<a href="' + esc(r.landing) + '" target="_blank" rel="noopener">' + esc(r.title) + "</a>" : esc(r.title);
    const by = [authors(r), r.venue, r.year].filter(Boolean).map(esc).join(" · ");
    const tags = [];
    if (r.in_library) tags.push('<span class="dv-tag have">' + t("已在库中") + "</span>");
    else if (r.pdf_url) tags.push('<span class="dv-tag pdf">PDF</span>');
    const acts = [];
    if (r.in_library) acts.push('<a class="btn sm line" href="' + readLink(r.in_library) + '">' + t("打开") + "</a>");
    else acts.push('<button class="btn sm accent" data-act="add">' + t("加入文献库") + "</button>");
    if (r.cited_by) acts.push("<span>" + t("被引 {n}", { n: r.cited_by }) + "</span>");
    if (r.doi) acts.push('<a href="https://doi.org/' + esc(r.doi) + '" target="_blank" rel="noopener">DOI</a>');
    if (r.pdf_url) acts.push('<a href="' + esc(r.pdf_url) + '" target="_blank" rel="noopener">PDF</a>');
    if (!r.in_library && r.landing) acts.push('<button class="linkish" data-act="browser" title="' + t("在取文浏览器里打开，看到 PDF 就自动入库") + '">' + t("在取文浏览器打开") + "</button>");
    li.innerHTML = "<h4>" + link + "</h4>" + '<div class="dv-by">' + by + "</div>" +
      (r.abstract ? '<p class="dv-abs">' + esc(r.abstract) + "</p>" : "") +
      '<div class="dv-acts">' + tags.join("") + acts.join("") + "</div>";
    const abs = li.querySelector(".dv-abs");
    if (abs) abs.onclick = () => abs.classList.toggle("open");
    li.querySelector('[data-act="add"]')?.addEventListener("click", (e) => add(r, li, e.currentTarget));
    li.querySelector('[data-act="browser"]')?.addEventListener("click", () => openBrowser({ rec: r }));
    return li;
  }

  async function add(r, li, btn) {
    btn.disabled = true;
    btn.textContent = t("正在下载 PDF…");
    try {
      const res = await PR.api("/api/discover/add", { method: "POST", body: { rec: r } });
      if (res.id) {
        r.in_library = res.id;
        li.replaceWith(item(r));
        PR.toast(res.new ? t("已加入文献库") : t("文献库里已经有这篇"), { label: t("打开"), fn: () => { location.href = readLink(res.id); } });
      } else if (res.browser) {
        btn.textContent = t("在取文浏览器里取全文");
        PR.toast(t("没有开放获取的 PDF。已在取文浏览器打开出版社页面：登录后点开 PDF，会自动入库"), null, 8000);
        watchCapture();
      }
    } catch (e) {
      btn.disabled = false;
      btn.textContent = t("加入文献库");
      PR.toast(esc(e.message));
    }
  }

  async function search(more) {
    const q = $("#dq").value.trim();
    if (!q) return;
    if (!more && (DOI.test(q) || /^https?:\/\//i.test(q))) {  // 粘贴的是 DOI 或链接：直接在取文浏览器打开
      return openBrowser({ ref: q });
    }
    page = more ? page + 1 : 1;
    const params = new URLSearchParams({ q, page, sort: $("#sort").value });
    if ($("#fromYear").value) params.set("from", $("#fromYear").value);
    if ($("#toYear").value) params.set("to", $("#toYear").value);
    if ($("#oaOnly").checked) params.set("oa", "1");
    lastQuery = params.toString();
    $("#searchEmpty").hidden = true;
    if (!more) { $("#results").innerHTML = '<li class="hint">' + t("检索中…") + "</li>"; $("#total").textContent = ""; }
    $("#moreBtn").disabled = true;
    try {
      const res = await PR.api("/api/discover/search?" + params);
      if (!more) $("#results").innerHTML = res.notice ? '<li class="hint dv-notice">' + esc(res.notice) + "</li>" : "";
      res.results.forEach((r) => $("#results").appendChild(item(r)));
      $("#total").textContent = t("约 {n} 条结果", { n: res.total.toLocaleString() });
      $("#moreBtn").hidden = res.results.length < 20;
      if (!res.results.length && !more) $("#results").innerHTML = '<li class="hint">' + t("没有找到") + "</li>";
    } catch (e) {
      $("#results").innerHTML = '<li class="dv-err">' + esc(e.message) + "</li>";
    } finally {
      $("#moreBtn").disabled = false;
    }
  }
  $("#searchForm").onsubmit = (e) => { e.preventDefault(); search(false); };
  $("#moreBtn").onclick = () => search(true);
  ["sort", "oaOnly", "fromYear", "toYear"].forEach((id) => $("#" + id).addEventListener("change", () => { if (lastQuery) search(false); }));

  /* ---------- 取文浏览器 ---------- */
  async function openBrowser(body) {
    try {
      const res = await PR.api("/api/discover/open", { method: "POST", body: body || {} });
      if (res.id) {
        PR.toast(t("文献库里已经有这篇"), { label: t("打开"), fn: () => { location.href = readLink(res.id); } });
        return;
      }
      PR.toast(body && (body.rec || body.ref) ? t("已在取文浏览器打开。看到 PDF 就会自动入库") : t("取文浏览器已打开。在里面打开的 PDF 都会自动入库"), null, 6000);
      watchCapture();
    } catch (e) { PR.toast(esc(e.message)); }
  }
  $("#browserBtn").onclick = () => openBrowser({});

  function watchCapture() {
    clearTimeout(captureTimer);
    pollCapture();
  }
  async function pollCapture() {
    let st;
    try { st = await PR.api("/api/discover/capture"); } catch (e) { st = null; }
    if (st) renderCapture(st);
    if (st && st.running) captureTimer = setTimeout(pollCapture, 2500);
  }
  function renderCapture(st) {
    const box = $("#capture");
    const recent = (st.recent || []).slice(0, 6);
    box.hidden = !st.running && !recent.length;
    const keys = recent.map((r) => r.url + r.state).join("|");
    if (captureSeen !== null && keys !== captureSeen) {
      const done = recent.find((r) => r.state === "added");
      if (done) { loadState(); PR.toast(t("已入库：{title}", { title: esc(done.title) }), { label: t("打开"), fn: () => { location.href = readLink(done.id); } }); }
    }
    captureSeen = keys;
    const label = { adding: t("正在入库…"), added: t("已入库"), exists: t("已在库中"), error: t("入库失败") };
    box.innerHTML = "<h5>" + (st.running ? '<span class="dot"></span>' : "") + t("取文浏览器") +
      (st.waiting ? " · " + t("等 {n} 篇的 PDF", { n: st.waiting }) : "") + "</h5>" +
      (recent.length ? "<ul>" + recent.map((r) => "<li>" + (r.id ? '<a href="' + readLink(r.id) + '">' + esc(r.title || r.url) + "</a>" : esc(r.title || r.url)) +
        ' <span class="hint' + (r.state === "error" ? " dv-err" : "") + '">' + (r.time || "") + " " + label[r.state] + (r.error ? ": " + esc(r.error) : "") + "</span></li>").join("") + "</ul>"
        : '<p class="hint">' + t("在这个窗口里打开 DOI、登录、点开 PDF，就会自动放进文献库") + "</p>");
  }

  /* ---------- 每日更新 ---------- */
  async function loadState() {
    state = await PR.api("/api/discover/state");
    renderDaily();
    renderCapture(state.capture);
    if (state.capture.running) watchCapture();
    if (state.running) setTimeout(loadState, 3000);
  }

  function renderDaily() {
    const s = state;
    $("#hour").value = s.hour;
    const run = s.running ? t("正在更新：{topic}（{done}/{total}）", { topic: s.running.topic || "…", done: s.running.done, total: s.running.total }) : "";
    $("#dailyStatus").textContent = run || (s.last_run ? t("上次更新 {when}。服务开着时每天自动跑一次，错过的日子下次启动时补上", { when: PR.relTime(s.last_run) })
      : t("还没跑过。服务开着时每天自动跑一次"));
    $("#runBtn").disabled = !!s.running || !s.topics.some((tp) => tp.enabled);
    $("#keyHint").textContent = s.key_from_env ? t("正在用环境变量 OPENALEX_API_KEY 里的 key") : s.has_key ? t("已保存 key。留空保存可以清除")
      : t("没填 key 时用 OpenAlex 按 IP 共享的免费额度；填上自己的免费 key 有单独额度");
    $("#pendingBadge").hidden = !s.pending.length;
    $("#pendingBadge").textContent = s.pending.length;
    $("#pendingCount").textContent = s.pending.length || "";
    renderTopics();
    $("#pending").innerHTML = "";
    if (!s.pending.length) $("#pending").innerHTML = '<li class="hint">' + t("没有") + "</li>";
    s.pending.forEach((p) => {
      const li = PR.el("li");
      li.innerHTML = '<div class="t">' + esc(p.rec.title) + '</div><div class="m">' + [p.topic, p.rec.venue, p.rec.date].filter(Boolean).map(esc).join(" · ") + "</div>" +
        '<div class="dv-row"><button class="btn sm accent" data-a="open">' + t("取全文") + '</button><button class="btn sm" data-a="skip">' + t("忽略") + "</button></div>";
      li.querySelector('[data-a="open"]').onclick = () => openBrowser({ rec: p.rec });
      li.querySelector('[data-a="skip"]').onclick = async () => { state = { ...state, ...(await PR.api("/api/discover/dismiss", { method: "POST", body: { key: p.key } })) }; renderDaily(); };
      $("#pending").appendChild(li);
    });
    $("#log").innerHTML = s.log.some((e) => e.error || e.added.length || e.pending || e.via) ? "" : '<li class="hint">' + t("还没有") + "</li>";
    s.log.filter((e) => e.error || e.added.length || e.pending || e.via).forEach((e) => {
      const li = PR.el("li");
      const parts = [];
      if (e.error) parts.push('<span class="dv-err">' + esc(e.error) + "</span>");
      else if (e.via === "browser") parts.push(t("取文浏览器取到全文"));
      else {
        parts.push(t("新论文 {n} 篇，入库 {a} 篇", { n: e.found || 0, a: e.added.length }));
        if (e.screened_out) parts.push(t("AI 筛掉 {n} 篇", { n: e.screened_out }));
        if (e.pending) parts.push(t("{n} 篇待取全文", { n: e.pending }));
        if (e.source === "crossref") parts.push(t("OpenAlex 额度用完，这次用 Crossref 查（没有 arXiv），之后会补查"));
      }
      li.innerHTML = '<div><strong>' + esc(e.topic) + '</strong> <span class="when">' + PR.relTime(e.time) + "</span></div><div class=\"hint\">" + parts.join(" · ") + "</div>" +
        (e.added.length ? "<ul>" + e.added.map((a) => '<li><a href="' + readLink(a.id) + '">' + esc(a.title || a.id) + "</a></li>").join("") + "</ul>" : "");
      $("#log").appendChild(li);
    });
  }

  function renderTopics() {
    const box = $("#topics");
    box.innerHTML = "";
    if (!state.topics.length && editing === null) box.innerHTML = '<p class="hint">' + t("还没有主题。点“添加主题”写上关键词，每天自动收进新发表的论文") + "</p>";
    state.topics.forEach((tp, i) => box.appendChild(editing === i ? topicForm(tp, i) : topicCard(tp, i)));
    if (editing === state.topics.length) box.appendChild(topicForm({ name: "", query: "", brief: "", category: "", enabled: true, ai_filter: true, max_per_run: 8 }, editing));
  }

  function topicCard(tp, i) {
    const div = PR.el("div", { class: "dv-topic" + (tp.enabled ? "" : " off") });
    const meta = [tp.category ? t("放进分类：{c}", { c: tp.category }) : t("不放进分类"), tp.ai_filter ? t("AI 筛选") : t("只按关键词"),
      t("每次最多 {n} 篇", { n: tp.max_per_run }), tp.last_run ? t("上次 {when} 入库 {n} 篇", { when: PR.relTime(tp.last_run), n: tp.last_count || 0 }) : ""].filter(Boolean);
    div.innerHTML = '<div class="dv-topic-head"><strong>' + esc(tp.name) + "</strong>" +
      '<button class="btn sm" data-a="run">' + t("只跑这个") + '</button><button class="btn sm" data-a="edit">' + t("编辑") + "</button></div>" +
      '<div class="dv-topic-meta">' + meta.map(esc).join(" · ") + "</div>" + '<div class="dv-topic-q">' + esc(tp.query) + "</div>";
    div.querySelector('[data-a="edit"]').onclick = () => { editing = i; renderTopics(); };
    div.querySelector('[data-a="run"]').onclick = () => runNow(tp.id);
    return div;
  }

  function topicForm(tp, i) {
    const div = PR.el("div", { class: "dv-topic" });
    div.innerHTML = '<form>' +
      '<label>' + t("名字") + '<input type="text" name="name" required maxlength="60"></label>' +
      '<label>' + t("检索词（标题或摘要里要出现；用 AND / OR 和引号组合）") + '<textarea name="query" required></textarea></label>' +
      '<label>' + t("要什么、不要什么（给 AI 筛选看，一两句话）") + '<textarea name="brief"></textarea></label>' +
      '<label>' + t("放进分类") + '<input type="text" name="category" list="categoryList" placeholder="' + t("留空则不放进分类") + '"></label>' +
      '<div class="dv-row"><label class="dv-inline"><input type="checkbox" name="enabled"> ' + t("每天自动跑") + '</label>' +
      '<label class="dv-inline"><input type="checkbox" name="ai_filter"> ' + t("AI 筛选") + '</label>' +
      '<label class="dv-inline">' + t("每次最多") + ' <input type="number" name="max_per_run" min="1" max="30" style="width:60px"> ' + t("篇") + "</label></div>" +
      '<div class="dv-row"><button class="btn sm accent" type="submit">' + t("保存") + '</button><button class="btn sm" type="button" data-a="cancel">' + t("取消") + "</button>" +
      (i < state.topics.length ? '<span class="grow" style="flex:1"></span><button class="btn sm danger" type="button" data-a="del">' + t("删除主题") + "</button>" : "") + "</div></form>";
    const f = div.querySelector("form");
    ["name", "query", "brief", "category", "max_per_run"].forEach((k) => { f.elements[k].value = tp[k] == null ? "" : tp[k]; });
    f.elements.enabled.checked = tp.enabled !== false;
    f.elements.ai_filter.checked = tp.ai_filter !== false;
    f.onsubmit = async (e) => {
      e.preventDefault();
      const next = { ...tp, name: f.elements.name.value, query: f.elements.query.value, brief: f.elements.brief.value, category: f.elements.category.value,
        enabled: f.elements.enabled.checked, ai_filter: f.elements.ai_filter.checked, max_per_run: Number(f.elements.max_per_run.value) || 8 };
      const topics = state.topics.slice();
      topics[i] = next;
      await saveTopics(topics);
    };
    div.querySelector('[data-a="cancel"]').onclick = () => { editing = null; renderTopics(); };
    div.querySelector('[data-a="del"]')?.addEventListener("click", () => saveTopics(state.topics.filter((_, j) => j !== i)));
    return div;
  }

  async function saveTopics(topics) {
    try {
      state = { ...state, ...(await PR.api("/api/discover/topics", { method: "POST", body: { topics } })) };
      editing = null;
      renderDaily();
    } catch (e) { PR.toast(esc(e.message)); }
  }
  $("#addTopic").onclick = () => { editing = state.topics.length; renderTopics(); };

  async function runNow(topic) {
    try {
      state = { ...state, ...(await PR.api("/api/discover/run", { method: "POST", body: { topic: topic || "" } })) };
      renderDaily();
      setTimeout(loadState, 2000);
    } catch (e) { PR.toast(esc(e.message)); }
  }
  $("#runBtn").onclick = () => runNow("");
  $("#hour").onchange = async () => { state = { ...state, ...(await PR.api("/api/discover/settings", { method: "POST", body: { hour: Number($("#hour").value) } })) }; renderDaily(); };
  $("#saveKey").onclick = async () => {
    state = { ...state, ...(await PR.api("/api/discover/settings", { method: "POST", body: { openalex_key: $("#keyInput").value } })) };
    $("#keyInput").value = "";
    renderDaily();
    PR.toast(state.has_key ? t("已保存") : t("已清除"));
  };

  boot().catch((e) => PR.toast(esc(e.message)));
})(window.PR);
