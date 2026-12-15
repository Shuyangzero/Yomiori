// 桌面版借用外面的服务：只认能连上的 .server.json；那个服务停了，连续两次连不上才交出去，而且只交一次
const test = require("node:test");
const assert = require("node:assert");
const fs = require("node:fs");
const http = require("node:http");
const os = require("node:os");
const path = require("node:path");
const watch = require("../../electron/backend-watch.cjs");

function serve(status = 200) {
  return new Promise(resolve => {
    const server = http.createServer((req, res) => { res.statusCode = req.url === "/api/config" ? status : 404; res.end("{}"); });
    server.listen(0, "127.0.0.1", () => resolve({ server, url: `http://127.0.0.1:${server.address().port}` }));
  });
}
const wait = ms => new Promise(r => setTimeout(r, ms));

test("running() accepts only a reachable local server recorded in .server.json", async () => {
  const home = fs.mkdtempSync(path.join(os.tmpdir(), "yomiori-watch-"));
  try {
    assert.strictEqual(await watch.running(home), null);
    const { server, url } = await serve();
    fs.writeFileSync(path.join(home, ".server.json"), JSON.stringify({ url }));
    assert.strictEqual(await watch.running(home), url);
    await new Promise(r => server.close(r));
    assert.strictEqual(await watch.running(home), null);
    fs.writeFileSync(path.join(home, ".server.json"), JSON.stringify({ url: "http://example.org:80" }));
    assert.strictEqual(await watch.running(home, async () => true), null);
  } finally { fs.rmSync(home, { recursive: true, force: true }); }
});

test("watch() hands over once after the server stops answering twice in a row", async () => {
  const { server, url } = await serve();
  const lost = [];
  watch.watch(url, { onLost: u => lost.push(u), interval: 20 });
  await wait(120);
  assert.deepStrictEqual(lost, []);
  await new Promise(r => server.close(r));
  await wait(300);
  assert.deepStrictEqual(lost, [url]);
});

test("one missed check is forgiven, and a server no longer in use is not watched", async () => {
  const answers = [true, false, true, false, true];
  const lost = [];
  const w = watch.watch("http://127.0.0.1:1", { onLost: u => lost.push(u), interval: 10, ping: async () => answers.shift() ?? true });
  await wait(150);
  w.stop();
  assert.deepStrictEqual(lost, []);
  let inUse = true;
  watch.watch("http://127.0.0.1:1", { onLost: u => lost.push(u), interval: 10, ping: async () => false, inUse: () => inUse });
  inUse = false;
  await wait(100);
  assert.deepStrictEqual(lost, []);
});
