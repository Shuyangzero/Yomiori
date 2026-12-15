/* 页面开着就连着一条 WebSocket，让服务知道还有人在用。
   用 start.cmd / start.sh 启动时，页面都关了、后台任务也做完了，服务会自己退出（见 yomiori/server/presence.py）。 */
(function () {
  "use strict";
  if (location.protocol !== "http:" || typeof WebSocket === "undefined") return;
  let retries = 0, dropped = false;
  // 服务停过一会儿（重启、更新）：那段时间没加载出来的图（原页、图表）重新要一次，不用整页刷新
  function reloadBrokenImages() {
    document.querySelectorAll("img").forEach((img) => {
      const src = (img.getAttribute("src") || "").replace(/[?&]reload=\d+$/, "");
      if (!src || src.startsWith("data:") || !img.complete || img.naturalWidth) return;
      img.src = src + (src.includes("?") ? "&" : "?") + "reload=" + Date.now();
    });
  }
  function connect() {
    let ws;
    try { ws = new WebSocket("ws://" + location.host + "/api/presence"); } catch (e) { return; }
    ws.onopen = () => { if (dropped) reloadBrokenImages(); retries = 0; dropped = false; };
    ws.onclose = () => { dropped = true; retries += 1; setTimeout(connect, Math.min(30000, 1000 * retries)); };  // 断了就重连（服务重启过）
  }
  connect();
})();
