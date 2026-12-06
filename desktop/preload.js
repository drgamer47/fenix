// Gives the setup screen a small, safe API to read and save settings (nothing else from Node is exposed).
const { contextBridge, ipcRenderer } = require("electron");

contextBridge.exposeInMainWorld("fenixSettings", {
  get: () => ipcRenderer.invoke("settings:get"),
  save: (form) => ipcRenderer.invoke("settings:save", form),
  openData: () => ipcRenderer.invoke("settings:openData"),
});
