// Only the code editor view gets this.
const { contextBridge, ipcRenderer } = require("electron");

contextBridge.exposeInMainWorld("fenixEditor", {
  call: (request) => ipcRenderer.invoke("editor:call", request),
  hide: () => ipcRenderer.send("editor:toggle", false),
  onShow: (fn) => ipcRenderer.on("editor:show", (_e, rel) => fn(rel)),  // a file Fenix just changed
});
