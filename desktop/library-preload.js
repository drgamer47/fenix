// Only the library view gets this.
const { contextBridge, ipcRenderer } = require("electron");

contextBridge.exposeInMainWorld("fenixLibrary", {
  call: (request) => ipcRenderer.invoke("library:call", request),
  add: (name, bytes) => ipcRenderer.invoke("library:add", { name, bytes }),
  addSmall: (id, bytes) => ipcRenderer.invoke("library:add", { id, bytes }),
  hide: () => ipcRenderer.send("library:toggle", false),
});
