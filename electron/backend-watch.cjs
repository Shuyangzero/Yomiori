// 桌面版可以借用同一份数据上已经在跑的 Yomiori 服务（命令行或 start 脚本起的），免得两个后端抢一个文献库。
// 借用时盯着它：连续几次连不上，就交给 onLost，由桌面版自己起后端接上。
const fs = require("fs");
const http = require("http");
const path = require("path");

function alive(url, timeout = 1500) {
  return new Promise(resolve => {
    const req = http.get(url + "/api/config", res => { res.resume(); resolve(res.statusCode === 200); });
    req.setTimeout(timeout, () => req.destroy());
    req.on("error", () => resolve(false));
  });
}

// 数据目录里 .server.json 记着正在跑的服务地址；能连上才算数（和 yomiori serve 的判断一样）
async function running(home, ping = alive) {
  let url;
  try {
    url = JSON.parse(fs.readFileSync(path.join(home, ".server.json"), "utf8")).url;
  } catch { return null; }
  if (!/^http:\/\/127\.0\.0\.1:\d+$/.test(url || "")) return null;
  return await ping(url) ? url : null;
}

function watch(url, { onLost, inUse = () => true, ping = alive, interval = 3000, misses = 2 }) {
  let missed = 0, checking = false, stopped = false;
  const timer = setInterval(async () => {
    if (stopped || checking) return;
    if (!inUse()) return stop();
    checking = true;
    const ok = await ping(url);
    checking = false;
    if (stopped) return;
    if (ok) { missed = 0; return; }
    if (++missed < misses) return;
    stop();
    onLost(url);
  }, interval);
  timer.unref?.();
  function stop() { stopped = true; clearInterval(timer); }
  return { stop };
}

module.exports = { alive, running, watch };
