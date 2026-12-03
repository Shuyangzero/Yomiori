const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const { test } = require("node:test");

function settings() {
  const dialog = { addEventListener() {} };
  const PR = { t: (s, v = {}) => s.replace(/\{(\w+)\}/g, (_, k) => v[k]),
    esc: String, icon: () => "", settingsTabs: {}, $$: () => [],
    $: (selector) => selector === "#settingsDlg" ? dialog : null };
  const context = { window: { PR, addEventListener() {} }, document: { addEventListener() {} },
    location: { search: "" }, URLSearchParams };
  for (const name of ["settings.js", "settings-models.js", "settings-api.js", "settings-translation.js", "settings-chat.js"]) {
    vm.runInNewContext(fs.readFileSync("yomiori/web/js/common/" + name, "utf8"), context);
  }
  const state = {
    cfg: { engine: "codex", claude: { model: "", reasoning_effort: "" }, codex: { model: "", reasoning_effort: "", service_tier: "" }, openai: {} },
    chat: { models: [{ id: "opus", name: "Claude Opus", engine: "claude", model: "opus" }], default: "opus" },
    sources: [{ id: "claude", name: "Claude Code", installed: true }, { id: "codex", name: "Codex CLI", installed: true }],
    models: { claude: { models: [{ id: "opus", name: "Opus" }, { id: "sonnet", name: "Sonnet" }] },
      codex: { default: "gpt-6.2-sol", models: [{ id: "gpt-6.2-sol", name: "GPT-6.2-Sol", reasoning_levels: ["low", "medium", "high"] }] } },
    presets: [],
  };
  PR.settingsRender = () => {};
  PR.saveModelSettings = () => { state.saved = PR.settingsTabs.engine.collect(state); };
  const pick = (role, part, value) => PR.settingsTabs.chat.change({ target: { value, dataset: { role, part }, matches: () => false } }, state);
  return { PR, state, pick };
}

test("settings show one row each for translation and Ask AI, with source, model and effort selects", () => {
  const { PR, state } = settings();
  const html = PR.settingsTabs.chat.render(state);
  for (const role of ["translate", "chat"]) {
    for (const part of ["source", "model", "effort"]) assert.match(html, new RegExp('data-role="' + role + '" data-part="' + part + '"'));
  }
  assert.doesNotMatch(html, /model-role/);
  assert.doesNotMatch(html, /model-chip/);  // Claude Code、Codex 的模型自动列出，不再显示成一排标签
});

test("changing translation selects writes the translation config without adding list entries", () => {
  const { state, pick } = settings();
  pick("translate", "model", "gpt-6.2-sol");
  pick("translate", "effort", "high");
  assert.equal(state.saved.engine, "codex");
  assert.equal(state.saved.codex.model, "gpt-6.2-sol");
  assert.equal(state.saved.codex.reasoning_effort, "high");
  pick("translate", "source", "claude");
  assert.equal(state.saved.engine, "claude");
  assert.equal(state.saved.claude.model, "");
  assert.equal(state.chat.models.length, 1);
});

test("changing the Ask AI selects reuses a matching entry or adds one, and effort edits the default in place", () => {
  const { state, pick } = settings();
  pick("chat", "model", "sonnet");
  assert.equal(state.chat.models.length, 2);
  const sonnet = state.chat.models[1];
  assert.equal(sonnet.model, "sonnet");
  assert.equal(state.chat.default, sonnet.id);
  pick("chat", "effort", "max");
  assert.equal(sonnet.reasoning_effort, "max");
  pick("chat", "model", "haiku");  // the entry this row just added is edited, not kept as a leftover
  assert.equal(state.chat.models.length, 2);
  assert.equal(sonnet.model, "haiku");
  pick("chat", "model", "opus");  // back to an existing entry: the temporary one goes away, the original stays
  assert.equal(state.chat.default, "opus");
  assert.deepEqual(state.chat.models.map((m) => m.id), ["opus"]);
});

test("switching the Ask AI source keeps entries that were already in the list", () => {
  const { state, pick } = settings();
  pick("chat", "source", "codex");
  pick("chat", "model", "gpt-6.2-sol");
  pick("chat", "source", "claude");
  assert.equal(state.chat.default, "opus");
  assert.deepEqual(state.chat.models.map((m) => m.model), ["opus"]);
});
