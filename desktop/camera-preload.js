// Only the camera view gets this.
const { contextBridge, ipcRenderer } = require("electron");

contextBridge.exposeInMainWorld("fenixCamera", {
  attach: (image) => ipcRenderer.invoke("camera:attach", image),
  presence: (body) => ipcRenderer.invoke("camera:presence", body),
  hide: () => ipcRenderer.send("camera:toggle", false),
});
