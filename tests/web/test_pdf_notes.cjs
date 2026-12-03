// Notes on original PDF pages are ordinary reader notes with a page and rectangles,
// and shortcuts route to page turning / PDF zoom before the paragraph actions.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const { test } = require("node:test");

const read = name => fs.readFileSync(path.join(__dirname, "../../yomiori/web/js/reader/", name), "utf8");
const plain = v => JSON.parse(JSON.stringify(v));

function notesModule() {
  const saved = [], toasts = [], opened = [];
  const PR = {
    state: { reader: { notes: {} } }, prefs: { penColors: { marker: "blue" } },
    myNotes: () => Object.values(PR.state.reader.notes), uid: () => "n1", nowIso: () => "2026-12-02T10:00:00+08:00",
    saveNote: n => { saved.push(plain(n)); PR.state.reader.notes[n.id] = n; },
    toast: (text, action) => toasts.push({ text, label: action && action.label }), t: s => s,
    persistReaderPrefs: () => {}, notesPanelOpen: () => false, openSide: k => opened.push("side:" + k),
    renderNotesPanel: id => opened.push("edit:" + id), on() {}, debounce: f => f, $$: () => [],
  };
  const document = { addEventListener() {}, body: {} };
  class MutationObserver { observe() {} }
  vm.runInNewContext(read("pdf-notes.js"), { window: { PR }, document, MutationObserver, setTimeout, CSS: { escape: s => s } });
  return { PR, saved, toasts, opened };
}
const selection = { text: "We train a sparse autoencoder.", page: 2, rects: [[.1, .2, .5, .02]], anchor: undefined };

test("a highlight is saved with its page, rectangles and the pen colour, with undo offered", () => {
  const { PR, saved, toasts, opened } = notesModule();
  PR.addPdfNote(selection, "highlight");
  assert.deepEqual(saved, [{ id: "n1", kind: "highlight", color: "blue", quote: selection.text, body: "",
    created: "2026-12-02T10:00:00+08:00", pdf: { page: 2, rects: [[.1, .2, .5, .02]] } }]);
  assert.equal(toasts[0].label, "撤销");
  assert.deepEqual(opened, [], "a highlight does not open an editor");
});

test("a note or question opens its editor in the notes panel and remembers a chosen colour", () => {
  const { PR, saved, opened } = notesModule();
  PR.addPdfNote({ ...selection, anchor: "p3" }, "question", "pink");
  assert.equal(saved[0].kind, "question");
  assert.equal(saved[0].color, "pink");
  assert.equal(saved[0].anchor, "p3", "papers that also have parsed text keep the paragraph for sorting");
  assert.deepEqual(opened, ["side:notes", "edit:n1"]);
});

test("nothing is saved without rectangles on the page", () => {
  const { PR, saved } = notesModule();
  assert.equal(PR.addPdfNote({ ...selection, rects: [] }, "highlight"), null);
  assert.deepEqual(saved, []);
});

test("notes on pages sort by page, then by position on the page", () => {
  const { PR } = notesModule();
  const at = (page, top) => PR.pdfNoteOrder({ pdf: { page, rects: [[0, top, .1, .01]] } });
  assert.ok(at(1, .9) < at(2, .1));
  assert.ok(at(2, .1) < at(2, .5));
});

test("PDF reading takes page and zoom keys first; paragraph keys fall back otherwise", () => {
  const calls = [];
  const PR = { blockAction: id => { calls.push("block:" + id); return true; }, pageStep: d => calls.push("panel:" + d), bumpFont: d => calls.push("font:" + d) };
  vm.runInNewContext(read("keys.js"), { window: { PR } });
  PR.pdfMainAction = id => ({ next: true, copy: false })[id];
  assert.equal(PR.runAction("next"), true);
  assert.equal(PR.runAction("copy"), false, "no paragraph to copy on a PDF page");
  assert.equal(PR.runAction("fontUp"), true, "keys PDF reading does not claim run as usual");
  assert.deepEqual(calls, ["font:1"]);
  PR.pdfMainAction = () => undefined;
  PR.runAction("copy");
  assert.deepEqual(calls, ["font:1", "block:copy"]);
});
