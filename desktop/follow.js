// Follows any patch of the picture by what it looks like: used for things the object detector has no name for.
// A small colour template is taken from the still Fenix looked at, then searched for in each new frame.

const WIDTH = 320;  // frames are shrunk to this wide before searching
const N = 20;  // the template is N x N sample points, whatever its size on screen

const canvas = document.createElement("canvas");
const paint = canvas.getContext("2d", { willReadFrequently: true });

// The middle of the box matters most; its corners are usually background.
const WEIGHT = new Float32Array(N * N);
for (let j = 0; j < N; j++) for (let i = 0; i < N; i++) {
  const x = (i + 0.5) / N - 0.5, y = (j + 0.5) / N - 0.5;
  WEIGHT[j * N + i] = Math.exp(-(x * x + y * y) / 0.12);
}

function shrink(source, sourceWidth, sourceHeight) {
  canvas.width = WIDTH;
  canvas.height = Math.round(WIDTH * sourceHeight / sourceWidth);
  paint.drawImage(source, 0, 0, canvas.width, canvas.height);
  return paint.getImageData(0, 0, canvas.width, canvas.height);
}

const patch = new Float32Array(N * N * 3);

// How much the brightness varies inside a box: near 0 for a blank wall.
function contrast(frame, cx, cy, w, h) {
  const values = [];
  for (let j = 0; j < N; j++) for (let i = 0; i < N; i++) {
    const x = Math.max(0, Math.min(frame.width - 1, Math.round(cx - w / 2 + (i + 0.5) * w / N)));
    const y = Math.max(0, Math.min(frame.height - 1, Math.round(cy - h / 2 + (j + 0.5) * h / N)));
    const p = (y * frame.width + x) * 4;
    values.push((frame.data[p] + frame.data[p + 1] + frame.data[p + 2]) / 3);
  }
  const mean = values.reduce((a, b) => a + b) / values.length;
  return Math.sqrt(values.reduce((a, b) => a + (b - mean) ** 2, 0) / values.length);
}

// Reads the box centred on (cx, cy) and normalises it, so brighter or dimmer light doesn't matter.
function read(frame, cx, cy, w, h, out) {
  const { data, width, height } = frame;
  let sum = 0, total = 0;
  for (let j = 0, k = 0; j < N; j++) {
    const y = Math.max(0, Math.min(height - 1, Math.round(cy - h / 2 + (j + 0.5) * h / N)));
    for (let i = 0; i < N; i++, k += 3) {
      const x = Math.max(0, Math.min(width - 1, Math.round(cx - w / 2 + (i + 0.5) * w / N)));
      const p = (y * width + x) * 4, weight = WEIGHT[k / 3];
      out[k] = data[p]; out[k + 1] = data[p + 1]; out[k + 2] = data[p + 2];
      sum += (data[p] + data[p + 1] + data[p + 2]) * weight;
      total += 3 * weight;
    }
  }
  const mean = sum / total;
  let energy = 0;
  for (let k = 0; k < out.length; k++) {
    out[k] -= mean;
    energy += out[k] * out[k] * WEIGHT[(k / 3) | 0];
  }
  const scale = 1 / Math.sqrt(energy || 1);
  for (let k = 0; k < out.length; k++) out[k] *= scale;
  return out;
}

function alike(a, b) {  // 1 = identical
  let sum = 0;
  for (let k = 0; k < a.length; k++) sum += a[k] * b[k] * WEIGHT[(k / 3) | 0];
  return sum;
}

// still: a canvas; box: fractions {left, top, right, bottom} of it.
export function follower(still, box) {
  const first = shrink(still, still.width, still.height);
  let w = (box.right - box.left) * first.width, h = (box.bottom - box.top) * first.height;
  let x = (box.left + box.right) / 2 * first.width, y = (box.top + box.bottom) / 2 * first.height;
  if (w < 8 || h < 8) throw new Error("That is too small to follow. Hold it closer.");
  if (contrast(first, x, y, w, h) < 12) throw new Error("That spot is plain, with nothing to follow. Look again.");
  const original = read(first, x, y, w, h, new Float32Array(N * N * 3));
  const recent = Float32Array.from(original);  // adapts as the thing turns
  const startWidth = w, startHeight = h;
  let lost = true, frames = 0;  // start by searching everywhere: it may have moved since the still

  const score = (frame, cx, cy, bw, bh) => {
    read(frame, cx, cy, bw, bh, patch);
    return Math.max(alike(patch, original), alike(patch, recent) * 0.96);
  };

  function search(frame, cx, cy, rx, ry, step, sizes) {
    let best = { s: -1 };
    for (const [bw, bh] of sizes) {
      for (let dy = -ry; dy <= ry; dy += step) {
        for (let dx = -rx; dx <= rx; dx += step) {
          const px = cx + dx, py = cy + dy;
          if (px < 0 || py < 0 || px >= frame.width || py >= frame.height) continue;
          const s = score(frame, px, py, bw, bh);
          if (s > best.s) best = { s, x: px, y: py, w: bw, h: bh };
        }
      }
    }
    return best;
  }

  const around = (bw, bh, factors) => factors.map((f) => [bw * f, bh * f])
    .filter(([a]) => a > startWidth * 0.4 && a < startWidth * 2.5);

  // Returns where it is now, in the video's own pixels, or null if it can't be found.
  return function next(video) {
    const frame = shrink(video, video.videoWidth, video.videoHeight);
    let best;
    if (lost) {
      if (frames++ % 3) return null;  // searching everywhere is slower, so not every frame
      const step = Math.max(3, Math.round(Math.min(startWidth, startHeight) / 8));
      best = search(frame, frame.width / 2, frame.height / 2, frame.width / 2, frame.height / 2, step,
        around(startWidth, startHeight, [0.8, 1, 1.25]));
    } else {
      const reach = Math.round(Math.max(18, Math.max(w, h) * 0.4));
      best = search(frame, x, y, reach, reach, 3, around(w, h, [0.94, 1, 1.06]));
    }
    if (best.s >= 0) best = search(frame, best.x, best.y, 2, 2, 1, [[best.w, best.h]]);
    if (best.s < (lost ? 0.55 : 0.45)) {
      lost = true;
      return null;
    }
    lost = false;
    ({ x, y, w, h } = best);
    read(frame, x, y, w, h, patch);
    // learn how it looks now, but only while it is still recognisably the same thing
    if (best.s > 0.65 && alike(patch, original) > 0.3) {
      for (let k = 0; k < recent.length; k++) recent[k] = recent[k] * 0.85 + patch[k] * 0.15;
      let energy = 0;
      for (let k = 0; k < recent.length; k++) energy += recent[k] * recent[k] * WEIGHT[(k / 3) | 0];
      for (let k = 0; k < recent.length; k++) recent[k] /= Math.sqrt(energy || 1);
    }
    const scale = video.videoWidth / frame.width;
    return { x: (x - w / 2) * scale, y: (y - h / 2) * scale, width: w * scale, height: h * scale };
  };
}
