// Only the terminal view gets this: send and receive terminal data, use the clipboard, and hide itself.
const { contextBridge, ipcRenderer } = require("electron");

contextBridge.exposeInMainWorld("fenixTerm", {
  call: (request) => ipcRenderer.invoke("terminal:call", request),
  copy: (text) => ipcRenderer.send("terminal:copy", text),
  paste: () => ipcRenderer.invoke("terminal:paste"),
  hide: () => ipcRenderer.send("terminal:toggle", false),
});
