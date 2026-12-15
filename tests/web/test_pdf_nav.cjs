// Papers read directly as PDF: the PDF's bookmarks fill 目录, figure and table numbers in AI answers point at
// their pages, and hovering a link previews where it goes.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const { test } = require("node:test");

const SRC = fs.readFileSync(path.join(__dirname, "../../yomiori/web/js/reader/pdf-nav.js"), "utf8");
const NAV = {
  outline: [{ title: "1 Introduction", level: 0, page: 1, top: 0 }, { title: "2 Results <b>", level: 0, page: 2, top: 0.43 },
    { title: "2.1 Robustness", level: 1, page: 3, top: 0.1 }],
  links: { 1: [{ rect: [0.24, 0.25, 0.11, 0.02], page: 3, top: 0.1 }, { rect: [0.39, 0.25, 0.07, 0.02], url: "https://example.org/a?b=1&c=2" }] },
  figures: { fig: { 1: 2 }, tab: { "A.1": 3 } }, sections: { 2: [2, 0.43], "2.1": [3, 0.1] },
};

function load({ nav = NAV, pdfMain = true, page = 2 } = {}) {
  const requests = [];
  const PR = {
    pid: "pdf-paper", store: { mode: "server" }, pdfMain: () => pdfMain, pdfCurrentPage: () => page,
    state: { paper: { meta: { pages: [1, 2, 3].map(n => ({ n, img: "pages/page-00" + n + ".webp", w: 500, h: 700 })) }, blocks: [] } },
    xindex: { fig: { 9: "p9" }, tab: {}, sec: {}, eq: {}, alg: {}, lst: {} },
    t: (s, v) => s.replace(/\{(\w+)\}/g, (_, k) => v[k]), esc: s => String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/"/g, "&quot;"),
    imageUrl: name => "/p/pdf-paper/" + name, $$: () => [], $: () => null, on() {}, debounce: f => f,
  };
  const fetch = async url => { requests.push(url); return { ok: true, json: async () => nav }; };
  class MutationObserver { observe() {} }
  const document = { addEventListener() {}, body: { classList: { contains: () => false } } };
  vm.runInNewContext(SRC, { window: { PR }, fetch, document, MutationObserver, setTimeout, clearTimeout, history: {}, getSelection: () => ({ isCollapsed: true }) });
  return { PR, requests };
}

test("目录 lists the bookmarks with their place, marks where the reader is, and lists every page after them", async () => {
  const { PR, requests } = load();
  assert.match(PR.pdfNav.tocHtml(), /加载中/, "the first call fetches");
  await PR.pdfNav.load();
  await PR.pdfNav.load();
  assert.equal(requests.length, 1, "fetched once per paper");
  const html = PR.pdfNav.tocHtml();
  assert.match(html, /data-go-orig="2" data-top="0.43" class="l1" aria-current="location"><span class="outline-title">2 Results &lt;b>/);
  assert.match(html, /data-go-orig="3" data-top="0.1" class="l2"/);
  assert.match(html, /<div class="group">页面<\/div>/);
  assert.equal((html.match(/>第 \d 页</g) || []).length, 3);
});

test("without bookmarks 目录 says so and still lists the pages", async () => {
  const { PR } = load({ nav: { ...NAV, outline: [] } });
  await PR.pdfNav.load();
  const html = PR.pdfNav.tocHtml();
  assert.match(html, /没有自带书签目录/);
  assert.match(html, /data-go-orig="2" class="l1" aria-current="location">第 2 页/);
});

test("figure, table and numbered section links point at pages, without replacing parsed ones", async () => {
  const { PR } = load();
  await PR.pdfNav.load();
  assert.equal(PR.xindex.fig["1"], "orig-2");
  assert.equal(PR.xindex.tab["A.1"], "orig-3");
  assert.equal(PR.xindex.sec["2.1"], "orig-3");
  assert.equal(PR.xindex.fig["9"], "p9");
});

test("hover previews: a web link shows its address, an inner link a strip of the target page", async () => {
  const { PR } = load();
  await PR.pdfNav.load();
  const [inner, web] = NAV.links[1];
  assert.match(PR.pdfNav.preview(web), /打开网址.*https:\/\/example.org\/a\?b=1&amp;c=2/s);
  const peek = PR.pdfNav.preview(inner);
  assert.match(peek, /跳到第 3 页/);
  assert.match(peek, /src="\/p\/pdf-paper\/pages\/page-003.webp"/);
  assert.match(peek, /top:-56\.250%/, "the strip starts just above the target position");
});

test("papers with parsed text are left alone", async () => {
  const { PR, requests } = load({ pdfMain: false });
  assert.equal(await PR.pdfNav.load(), null);
  assert.equal(requests.length, 0);
});
