// The camera panel: a live preview. This view is destroyed when it is closed, which turns the camera off.
"use strict";
const api = window.fenixCamera;
const $ = (id) => document.getElementById(id);
const video = $("video");
let stream = null;

function problem(text) {
  window.stopTracking?.();
  video.style.display = "none";
  $("problem").style.display = "block";
  $("problem").textContent = text;
  $("ask").disabled = true;
}

// Apps such as OBS add pretend cameras that often show nothing. Never pick one unless the user does.
const VIRTUAL = /virtual|^obs[ -]|immersed|droidcam|iriun|manycam|xsplit|snap camera/i;
let ready = false;  // false while still choosing, so no still is taken from the wrong camera

const cameraList = async () => (await navigator.mediaDevices.enumerateDevices()).filter((d) => d.kind === "videoinput");
const open = (deviceId) => navigator.mediaDevices.getUserMedia({
  audio: false,
  video: { width: { ideal: 1920 }, height: { ideal: 1080 }, ...(deviceId ? { deviceId: { exact: deviceId } } : {}) },
});

// The camera the user last picked, else the first real one.
function preferred(cameras) {
  const saved = localStorage.getItem("camera");
  return cameras.find((c) => c.label && c.label === saved) || cameras.find((c) => c.label && !VIRTUAL.test(c.label));
}

async function start(chosen) {
  ready = false;
  stream?.getTracks().forEach((t) => t.stop());
  let cameras = [];
  try {
    cameras = await cameraList();
    if (!cameras.some((c) => c.label)) {  // names are only shown once a camera has been allowed
      (await open()).getTracks().forEach((t) => t.stop());
      cameras = await cameraList();
    }
    stream = await open(chosen || preferred(cameras)?.deviceId);
  } catch (e) {
    return problem(e.name === "NotFoundError" ? "No camera was found."
      : e.name === "NotReadableError" ? "Another app is using the camera. Close it, then reopen this panel."
      : "The camera is blocked. In Windows Settings, open Privacy & security > Camera and allow desktop apps.");
  }
  video.style.display = "";
  $("problem").style.display = "none";
  video.srcObject = stream;
  await video.play().catch(() => {});
  ready = true;
  $("ask").disabled = false;
  $("device").hidden = cameras.length < 2;
  $("device").replaceChildren(...cameras.map((c, i) => new Option(c.label || "Camera " + (i + 1), c.deviceId)));
  $("device").value = stream.getVideoTracks()[0].getSettings().deviceId;
}

// One still as a JPEG (base64), or "" if there is no picture. Also called by the app when Fenix is asked to look.
window.snapshot = (keep) => {
  if (!ready || !video.videoWidth || !stream?.active) return "";
  const scale = Math.min(1, 1920 / Math.max(video.videoWidth, video.videoHeight));
  const canvas = document.createElement("canvas");
  canvas.width = Math.round(video.videoWidth * scale);
  canvas.height = Math.round(video.videoHeight * scale);
  canvas.getContext("2d").drawImage(video, 0, 0, canvas.width, canvas.height);
  if (keep) window.lastStill = { canvas, at: Date.now() };  // what Fenix saw, to follow something in it
  return canvas.toDataURL("image/jpeg", 0.92).split(",")[1];
};

$("ask").onclick = async () => {
  const image = window.snapshot();
  if (!image) return;
  const r = await api.attach(image).catch(() => ({ error: "Fenix isn't answering." }));
  $("status").textContent = r.error || "Picture added to the chat. Type or say your question.";
};
$("device").onchange = () => {  // remembered for next time
  localStorage.setItem("camera", $("device").selectedOptions[0].text);
  start($("device").value);
};
$("close").onclick = () => api.hide();
start();
