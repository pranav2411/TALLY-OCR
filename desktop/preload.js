const { contextBridge, ipcRenderer } = require("electron");

contextBridge.exposeInMainWorld("tallyDesktop", {
  isDesktop: true,
  checkForUpdates: () => ipcRenderer.invoke("check-for-updates"),
});
