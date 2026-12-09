// Hand signs, on this PC only. A ready-made model knows seven; the user can also teach a thumbs up with their own
// hand. A sign counts only while watching sees it is the user.
import { FilesetResolver, GestureRecognizer } from "./node_modules/@mediapipe/tasks-vision/vision_bundle.mjs";

const $ = (id) => document.getElementById(id);
const video = $("video");
const pause = (ms) => new Promise((r) => setTimeout(r, ms));
const KEY = "thumbsUp";  // {yes: [...], no: [...]}
const CLOSE = 0.45;  // how near to one of the examples a hand must be
let hands = null, teaching = false, inARow = 0, quietUntil = 0;

const saved = () => JSON.parse(localStorage.getItem(KEY) || "null");

async function load() {
  hands ||= await GestureRecognizer.createFromOptions(
    await FilesetResolver.forVisionTasks("node_modules/@mediapipe/tasks-vision/wasm"),
    { baseOptions: { modelAssetPath: "models/gesture_recognizer.task", delegate: "CPU" }, runningMode: "IMAGE", numHands: 1 });
  return hands;
}

// The hand as numbers that don't depend on where it is or how big: from the wrist, in palm lengths.
function measure(found, source) {
  const w = source.videoWidth || source.width, h = source.videoHeight || source.height;
  const side = (found.handedness || found.handednesses)[0][0].categoryName;
  const flip = side === "Left" ? -1 : 1;  // so either hand works
  const points = found.landmarks[0].map((p) => [p.x * w, p.y * h, p.z * w]);
  const [wrist, knuckle] = [points[0], points[9]];
  const palm = Math.hypot(knuckle[0] - wrist[0], knuckle[1] - wrist[1], knuckle[2] - wrist[2]) || 1;
  return points.flatMap((p) => [flip * (p[0] - wrist[0]) / palm, (p[1] - wrist[1]) / palm, (p[2] - wrist[2]) / palm]);
}

// The model misses a hand that is small in a wide picture, so if the whole picture has none, look closer: the left,
// middle and right squares.
const square = document.createElement("canvas");
function find(source) {
  let found = hands.recognize(source);
  const w = source.videoWidth || source.width, h = source.videoHeight || source.height;
  if (found.landmarks.length || w <= h) return { found, view: source };
  square.width = square.height = h;
  for (const at of [0.5, 0, 1]) {
    square.getContext("2d").drawImage(source, (w - h) * at, 0, h, h, 0, 0, h, h);
    found = hands.recognize(square);
    if (found.landmarks.length) break;
  }
  return { found, view: square };
}

function shape(source) {
  const { found, view } = find(source);
  return found.landmarks.length ? measure(found, view) : null;
}

// Which sign is being made, e.g. "Open_Palm", or "" for none.
function signIn(source) {
  const { found, view } = find(source);
  if (!found.landmarks.length) return "";
  const examples = saved();
  if (examples && isThumbsUp(measure(found, view), examples)) return "Thumb_Up";
  const best = found.gestures[0]?.[0];
  return best && best.categoryName !== "None" && best.score >= 0.6 ? best.categoryName : "";
}

const apart = (a, b) => Math.sqrt(a.reduce((sum, v, i) => sum + (v - b[i]) ** 2, 0) / 21);
const nearest = (hand, examples) => Math.min(Infinity, ...examples.map((e) => apart(hand, e)));

function isThumbsUp(hand, examples) {
  const yes = nearest(hand, examples.yes);
  return yes < CLOSE && yes < nearest(hand, examples.no);
}

function show() {
  const have = !!saved();
  $("teach").textContent = have ? "Teach thumbs up again" : "Teach thumbs up";
  $("unteach").hidden = !have;
}

async function record(prompt, count) {
  const out = [];
  for (let i = 3; i > 0; i--) { $("gestureNote").textContent = `${prompt} Starting in ${i}...`; await pause(1000); }
  for (let i = 0; i < count; i++) {
    $("gestureNote").textContent = `${prompt} Keep moving it a little... ${count - i}`;
    const hand = video.videoWidth ? shape(video) : null;
    if (hand) out.push(hand);
    await pause(220);
  }
  return out;
}

$("teach").onclick = async () => {
  teaching = true;
  $("teach").disabled = true;
  try {
    await load();
    const yes = await record("Hold a thumbs up.", 25);
    if (yes.length < 12) throw new Error("I couldn't see your hand well enough. Hold it nearer, in good light.");
    const no = await record("Now other shapes: open hand, fist, peace sign.", 25);
    if (no.length < 8) throw new Error("I didn't see the other shapes. Try again.");
    const odd = no.filter((hand) => nearest(hand, yes) < 0.2).length;
    if (odd > no.length / 3) throw new Error("The two sets looked alike. Try again with clearly different shapes.");
    localStorage.setItem(KEY, JSON.stringify({ yes, no }));
    $("gestureNote").textContent = "Learned your thumbs up.";
  } catch (e) {
    $("gestureNote").textContent = e.message;
  }
  teaching = false;
  $("teach").disabled = false;
  show();
};
$("unteach").onclick = () => {
  localStorage.removeItem(KEY);
  $("gestureNote").textContent = "Forgotten.";
  show();
};

const signs = $("w-signs");
signs.checked = localStorage.getItem("handSigns") !== "off";
signs.onchange = () => localStorage.setItem("handSigns", signs.checked ? "on" : "off");
let last = "", done = "";  // the sign being held, and the one already answered

async function tick() {
  if (signs.checked && window.watching?.() && !teaching && video.videoWidth) {
    await load();
    const sign = signIn(video);
    inARow = sign && sign === last ? inARow + 1 : 0;
    last = sign;
    if (!sign) done = "";  // lower your hand before the same sign counts again
    if (inARow >= 2 && sign !== done && Date.now() > quietUntil) {  // held for a moment, not a passing shape
      const r = await window.fenixCamera.presence({ sign }).catch(() => ({}));
      quietUntil = Date.now() + 1500;
      if (r.counted) done = sign;
      if (r.note) $("gestureNote").textContent = r.note;
    }
  }
  setTimeout(tick, 250);
}

window.gesture = { load, shape, signIn, isThumbsUp, nearest };  // for testing
show();
tick();
