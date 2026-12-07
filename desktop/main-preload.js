// The Fenix page gets three desktop abilities: bring its window forward (e.g. when a voice request needs approval),
// get out of the way after opening something, and take a screenshot when the user asks Fenix about their screen.
const { contextBridge, ipcRenderer } = require("electron");

contextBridge.exposeInMainWorld("fenixDesktop", {
  show: () => ipcRenderer.send("window:show"),
  stepAside: () => ipcRenderer.send("window:step-aside"),
  captureScreen: () => ipcRenderer.invoke("screen:capture"),
  terminal: (open) => ipcRenderer.send("terminal:toggle", open),  // only shows or hides it
  editor: (open) => ipcRenderer.send("editor:toggle", open),  // only shows or hides it
  camera: (open) => ipcRenderer.send("camera:toggle", open),  // only shows or hides it
  cameraFrame: () => ipcRenderer.invoke("camera:frame"),  // a still, only while the panel is open
  cameraTrack: (label) => ipcRenderer.invoke("camera:track", label),  // "" stops
  library: (open) => ipcRenderer.send("library:toggle", open),  // only shows or hides it
  edited: (file) => ipcRenderer.send("editor:edited", file),
});
