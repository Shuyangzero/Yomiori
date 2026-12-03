const { contextBridge, ipcRenderer } = require("electron");

contextBridge.exposeInMainWorld("yomioriDesktop", {
  isElectron: true,
  platform: process.platform,
  windowZoom: (percent) => ipcRenderer.invoke("yomiori:window-zoom", percent),
  pickFolder: () => ipcRenderer.invoke("yomiori:pick-folder"),
  saveExport: (payload) => ipcRenderer.invoke("yomiori:save-export", payload),
  exportDirectory: () => ipcRenderer.invoke("yomiori:export-directory"),
  relaunch: () => ipcRenderer.invoke("yomiori:relaunch"),
  updateState: () => ipcRenderer.invoke("yomiori:update-state"),
  downloadUpdate: () => ipcRenderer.invoke("yomiori:update-download"),
  installUpdate: () => ipcRenderer.invoke("yomiori:update-install"),
  onUpdateState: (callback) => {
    const listener = (_event, state) => callback(state);
    ipcRenderer.on("yomiori:update-state", listener);
    return () => ipcRenderer.removeListener("yomiori:update-state", listener);
  },
  /* 退出软件前来一下：页面写完回一声，主进程才停后端（见 main.cjs） */
  onBeforeQuit: (callback) => {
    const listener = async () => {
      try {
        const result = await callback();
        const ok = result !== false && !(Array.isArray(result) && result.some(value => value === false));
        ipcRenderer.send("yomiori:page-saved", { ok });
      } catch (error) {
        ipcRenderer.send("yomiori:page-saved", { ok: false, error: error.message });
      }
    };
    ipcRenderer.on("yomiori:before-quit", listener);
    return () => ipcRenderer.removeListener("yomiori:before-quit", listener);
  },
});
