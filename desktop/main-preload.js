// The Fenix page gets one desktop ability: bring its window forward (e.g. when a voice request needs approval).
const { contextBridge, ipcRenderer } = require("electron");

contextBridge.exposeInMainWorld("fenixDesktop", {
  show: () => ipcRenderer.send("window:show"),
});
