// Follows one kind of thing in the camera picture with a red box. Runs entirely on this PC (MediaPipe object
// detector); nothing is sent anywhere while tracking.
import { FaceDetector, FilesetResolver, ObjectDetector } from "./node_modules/@mediapipe/tasks-vision/vision_bundle.mjs";
import { follower } from "./follow.js";

const video = document.getElementById("video");
const overlay = document.getElementById("box");
const paint = overlay.getContext("2d");
const status = document.getElementById("status");
const stopButton = document.getElementById("stop");
const idle = status.textContent;
const pause = (ms) => new Promise((r) => setTimeout(r, ms));

let detector = null;
let faces = null;  // finds that there is a face, not whose it is
let active = null;  // whichever of the two is in use
let wanted = "";  // what is being tracked, "" = nothing
let box = null;  // {x, y, width, height} in video pixels
let look = null;  // set when following by appearance instead of by kind
let seen = 0, lastFrame = -1, running = false;

const files = () => FilesetResolver.forVisionTasks("node_modules/@mediapipe/tasks-vision/wasm");

async function load(label) {
  if (label === "face") {
    faces ||= await FaceDetector.createFromOptions(await files(), {
      baseOptions: { modelAssetPath: "models/blaze_face_short_range.tflite", delegate: "CPU" }, runningMode: "VIDEO",
    });
    return faces;
  }
  detector ||= await ObjectDetector.createFromOptions(await files(), {
    baseOptions: { modelAssetPath: "models/efficientdet_lite0.tflite", delegate: "CPU" },
    runningMode: "VIDEO", scoreThreshold: 0.35, maxResults: 20,
  });
  await detector.setOptions({ categoryAllowlist: [label] });
  return detector;
}

const centre = (b) => [b.x + b.width / 2, b.y + b.height / 2];
const distance = (a, b) => Math.hypot(centre(a)[0] - centre(b)[0], centre(a)[1] - centre(b)[1]);

function draw() {
  overlay.width = video.clientWidth;
  overlay.height = video.clientHeight;
  overlay.style.left = video.offsetLeft + "px";
  overlay.style.top = video.offsetTop + "px";
  if (!box || performance.now() - seen > 700) return;
  const scale = video.clientWidth / video.videoWidth;
  const [x, y, w, h] = [box.x * scale, box.y * scale, box.width * scale, box.height * scale];
  paint.strokeStyle = "#ff1f1f";
  paint.lineWidth = 4;
  paint.strokeRect(x, y, w, h);
  paint.font = "600 15px Segoe UI, sans-serif";
  const label = " " + wanted + " ";
  const top = y > 22 ? y - 22 : y;
  paint.fillStyle = "#ff1f1f";
  paint.fillRect(x - 2, top, paint.measureText(label).width, 22);
  paint.fillStyle = "#fff";
  paint.fillText(label, x - 2, top + 16);
}

function step() {
  if (!wanted) { running = false; return; }
  if (video.videoWidth && video.currentTime !== lastFrame) {
    lastFrame = video.currentTime;
    const now = performance.now();
    const found = look ? [look(video)].filter(Boolean) : active.detectForVideo(video, now).detections.map((d) => ({
      x: d.boundingBox.originX, y: d.boundingBox.originY, width: d.boundingBox.width, height: d.boundingBox.height,
      score: d.categories[0].score,
    }));
    const recent = box && now - seen < 1000;
    // keep following the same one; otherwise take the one it is surest of
    found.sort((a, b) => (recent ? distance(a, box) - distance(b, box) : b.score - a.score));
    const next = found[0];
    if (next) {
      const ease = recent ? 0.6 : 1;
      box = {
        x: recent ? box.x + (next.x - box.x) * ease : next.x, y: recent ? box.y + (next.y - box.y) * ease : next.y,
        width: recent ? box.width + (next.width - box.width) * ease : next.width,
        height: recent ? box.height + (next.height - box.height) * ease : next.height,
      };
      seen = now;
    }
    status.textContent = now - seen < 700 ? `Tracking the ${wanted}.` : `Looking for the ${wanted}...`;
    draw();
  }
  setTimeout(step, 40);  // a timer, not screen redraws, which stop while the window is covered or the screen is off
}

window.stopTracking = () => {
  wanted = "";
  box = null;
  look = null;
  paint.clearRect(0, 0, overlay.width, overlay.height);
  stopButton.hidden = true;
  status.textContent = idle;
};

// Start following `label`. Resolves "found" once it is spotted, or "not seen" after a few seconds (it keeps looking).
window.track = async (label) => {
  window.stopTracking();
  for (let i = 0; i < 40 && !window.snapshot(); i++) await pause(250);  // the camera may still be starting
  if (!window.snapshot()) throw new Error("The camera didn't give a picture.");
  status.textContent = "Loading the tracker...";
  active = await load(label);
  wanted = label;
  box = null;
  seen = 0;
  stopButton.hidden = false;
  if (!running) { running = true; step(); }
  for (let i = 0; i < 16 && wanted === label && !seen; i++) await pause(250);
  return seen ? "found" : "not seen";
};

// Follow whatever is inside `area` (fractions of the still Fenix just looked at), whatever kind of thing it is.
window.trackRegion = async (name, area) => {
  window.stopTracking();
  const still = window.lastStill;
  if (!still || Date.now() - still.at > 90000) throw new Error("Look through the camera again first.");
  look = follower(still.canvas, area);
  wanted = name;
  seen = 0;
  lastFrame = -1;
  stopButton.hidden = false;
  if (!running) { running = true; step(); }
  for (let i = 0; i < 12 && wanted === name && !seen; i++) await pause(250);
  return seen ? "found" : "not seen";
};

stopButton.onclick = window.stopTracking;
