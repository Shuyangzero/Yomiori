// Ctrl+F for papers read directly as PDF: page characters become searchable text,
// hits map back to rectangles on the page, and a newer query cancels an older one.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const { test } = require("node:test");

const plain = v => JSON.parse(JSON.stringify(v));  // arrays from the vm sandbox have another Array prototype
const SRC = fs.readFileSync(path.join(__dirname, "../../yomiori/web/js/reader/pdf-find.js"), "utf8");
/* One line of characters starting at (x, y), each .01 wide and .02 tall; spaces are zero-width rows like PDFium gives. */
function line(text, x, y) {
  return [...text].map((c, i) => c === " " ? [" ", x + i * .01, y + .01, x + i * .01, y + .01] : [c, x + i * .01, y, x + i * .01 + .01, y + .02]);
}
function load({ pages = {}, blocks = [], fetchDelay = {} } = {}) {
  const requests = [];
  const PR = {
    state: { paper: { blocks, meta: { pages: Object.keys(pages).map(n => ({ n: Number(n) })) } } },
    imageUrl: name => "/p/x/" + name, $$: () => [], $: () => null,
  };
  const fetch = async url => {
    requests.push(url);
    const n = Number(url.match(/page-(\d+)/)[1]);
    if (fetchDelay[n]) await new Promise(r => setTimeout(r, fetchDelay[n]));
    return { ok: true, json: async () => pages[n] };
  };
  vm.runInNewContext(SRC, { window: { PR }, fetch, document: {}, setTimeout });
  return { find: PR.pdfFind, requests, PR };
}

test("page text keeps one space per gap and adds one at each line break", () => {
  const { find } = load();
  const chars = [...line("chart  reading", .1, .1), ...line("builds", .1, .2)];
  const { text, map } = find.pageText(chars);
  assert.equal(text, "chart reading builds");
  assert.equal(map.length, text.length);
  assert.equal(chars[map[text.indexOf("b")]][0], "b");
  assert.equal(map[text.lastIndexOf(" ")], -1, "the line-break space has no character");
});

test("search ignores case, matches across a line break and stops at none", () => {
  const { find } = load();
  const page = find.pageText([...line("A Sparse", .1, .1), ...line("autoencoder and a sparse code", .1, .2)]);
  assert.deepEqual(find.findIn(page, "sparse autoencoder").length, 1);
  assert.deepEqual(find.findIn(page, "SPARSE").length, 2);
  assert.deepEqual(plain(find.findIn(page, "   ")), []);
  assert.deepEqual(plain(find.findIn(page, "missing")), []);
});

test("a hit becomes one rectangle per line in page fractions", () => {
  const { find } = load();
  const chars = [...line("A Sparse", .1, .1), ...line("autoencoder", .1, .2)];
  const page = find.pageText(chars);
  const [[a, b]] = find.findIn(page, "sparse autoencoder");
  const rects = find.rectsFor(chars, page.map, a, b);
  assert.equal(rects.length, 2);
  const [first, second] = plain(rects).map(r => r.map(v => Math.round(v * 1000) / 1000));
  assert.deepEqual(first, [.12, .1, .06, .02]);
  assert.deepEqual(second, [.1, .2, .11, .02]);
});

test("search walks every page in order and a newer query supersedes an older one", async () => {
  const pages = { 1: line("zebra one", .1, .1), 2: line("nothing", .1, .1), 3: line("two zebra", .1, .5) };
  const { find, requests } = load({ pages, fetchDelay: { 2: 30 } });
  const older = find.search("zebra");
  const newer = find.search("ZEBRA");
  assert.equal(await older, null);
  const hits = await newer;
  assert.deepEqual(plain(hits.map(h => h.page)), [1, 3]);
  assert.equal(requests.length, 3, "each page is fetched once and cached");
  await find.search("one");
  assert.equal(requests.length, 3);
  assert.deepEqual(plain(await find.search("")), []);
});

test("only papers without parsed text use PDF search", () => {
  assert.equal(load({ pages: { 1: [] } }).find.enabled(), true);
  assert.equal(load({ pages: { 1: [] }, blocks: [{ id: "p1" }] }).find.enabled(), false);
  assert.equal(load().find.enabled(), false);
});
