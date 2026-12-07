// The library panel. Passwords are typed only here: this view is separate from the chat page.
"use strict";
const api = window.fenixLibrary;
const $ = (id) => document.getElementById(id);
let state = { exists: false, unlocked: false, keys: 0, files: [] };
let drawn = "";

function say(text, bad) {
  $("status").textContent = text;
  $("status").className = bad ? "bad" : "";
}

async function run(request, working) {
  if (working) say(working);
  const r = await api.call(request).catch(() => ({ error: "Fenix isn't answering." }));
  if (r.error) say(r.error, true);
  else if (working) say("");
  await refresh();
  return r;
}

async function refresh() {
  const r = await api.call({ op: "state" }).catch(() => null);
  if (r && !r.error) { state = r; draw(); }
}

function button(label, onclick) {
  const b = document.createElement("button");
  b.textContent = label;
  b.onclick = () => onclick(b);
  return b;
}

function draw() {
  const section = !state.exists ? "setup" : state.unlocked ? "open" : "locked";
  for (const s of document.querySelectorAll("section")) s.classList.toggle("on", s.id === section);
  $("lock").hidden = section !== "open";
  $("keyUnlock").hidden = !state.keys;
  $("keyState").textContent = state.keys ? "A security key is set up. Your password still works too." : "No security key set up.";
  $("keyRemove").hidden = !state.keys;
  const words = $("search").value.toLowerCase().split(/\s+/).filter(Boolean);
  const shown = state.files.filter((f) => words.every((w) => (f.name + " " + f.added).toLowerCase().includes(w))).reverse();
  const key = JSON.stringify(shown);
  if (key === drawn) return;  // don't redraw under the mouse
  drawn = key;
  $("list").textContent = shown.length ? "" : state.files.length ? "Nothing matches." : "No files yet.";
  for (const f of shown) {
    const row = document.createElement("div");
    row.className = "file";
    const name = document.createElement("div");
    name.className = "name";
    name.append(f.name);
    const info = document.createElement("small");
    info.textContent = `Added ${f.added}, ${f.size < 1048576 ? Math.ceil(f.size / 1024) + " KB" : (f.size / 1048576).toFixed(1) + " MB"}`;
    name.append(info);
    row.append(name,
      button("Ask about", () => run({ op: "ask", id: f.id }, "Attaching to the chat...")),
      button("Save a copy", () => run({ op: "export", id: f.id })),
      button("Delete", (b) => {  // two clicks
        if (b.textContent === "Delete") { b.textContent = "Really delete?"; setTimeout(() => { b.textContent = "Delete"; }, 4000); }
        else run({ op: "remove", id: f.id });
      }));
    $("list").append(row);
  }
}

// A big photo also gets a smaller copy, which is what Claude is shown.
async function smallCopy(file) {
  if (!/^image\/(png|jpeg|webp|bmp)$/.test(file.type)) return null;
  const image = await createImageBitmap(file);
  const scale = Math.min(1, 2000 / Math.max(image.width, image.height));
  if (scale === 1 && file.size < 3_500_000 && file.type !== "image/bmp") return null;
  const canvas = document.createElement("canvas");
  canvas.width = Math.round(image.width * scale);
  canvas.height = Math.round(image.height * scale);
  const paint = canvas.getContext("2d");
  paint.fillStyle = "#fff";
  paint.fillRect(0, 0, canvas.width, canvas.height);
  paint.drawImage(image, 0, 0, canvas.width, canvas.height);
  const blob = await new Promise((done) => canvas.toBlob(done, "image/jpeg", 0.88));
  return new Uint8Array(await blob.arrayBuffer());
}

async function addFiles(list) {
  if (!state.unlocked) return say("Unlock the library first.", true);
  let added = 0;
  for (const file of [...list]) {
    if (file.size > 25 * 1024 * 1024) { say(`${file.name} is too big (25 MB at most).`, true); continue; }
    say(`Adding ${file.name}...`);
    const r = await api.add(file.name, new Uint8Array(await file.arrayBuffer()));
    if (r.error) { say(r.error, true); continue; }
    const small = await smallCopy(file).catch(() => null);
    if (small) await api.addSmall(r.id, small);
    added++;
  }
  if (added) say(`Added ${added} ${added === 1 ? "copy" : "copies"}. Keep the originals.`);
  await refresh();
}

function newPassword(first, second) {
  if ($(first).value !== $(second).value) { say("The two passwords don't match.", true); return null; }
  return $(first).value;
}

const clearPasswords = () => document.querySelectorAll("input[type=password]").forEach((i) => { i.value = ""; });

$("createForm").onsubmit = async (e) => {
  e.preventDefault();
  const password = newPassword("new1", "new2");
  if (password === null) return;
  const r = await run({ op: "create", password }, "Creating...");
  if (!r.error) clearPasswords();
};
$("unlockForm").onsubmit = async (e) => {
  e.preventDefault();
  const r = await run({ op: "unlock", password: $("password").value }, "Unlocking...");
  if (!r.error) clearPasswords();
};
$("changeForm").onsubmit = async (e) => {
  e.preventDefault();
  const password = newPassword("change1", "change2");
  if (password === null) return;
  const r = await run({ op: "change_password", password }, "Changing...");
  if (!r.error) { clearPasswords(); say("Password changed."); }
};
const keyAction = async (request, done) => {
  for (const b of document.querySelectorAll("button[id^=key]")) b.disabled = true;
  const r = await run(request, "Follow the Windows prompt, then touch your key. Adding a key takes two touches.");
  for (const b of document.querySelectorAll("button[id^=key]")) b.disabled = false;
  if (!r.error && done) say(done);
};
$("keyUnlock").onclick = () => keyAction({ op: "key_unlock" });
$("keyPin").onclick = () => keyAction({ op: "key_add", pin: true }, "The key can now unlock the library.");
$("keyTouch").onclick = () => keyAction({ op: "key_add", pin: false }, "The key can now unlock the library.");
$("keyRemove").onclick = () => run({ op: "key_remove" });
$("lock").onclick = () => run({ op: "lock" });
$("close").onclick = () => api.hide();
$("addButton").onclick = () => $("pick").click();
$("pick").onchange = (e) => { addFiles([...e.target.files]); e.target.value = ""; };
$("search").oninput = draw;
window.addEventListener("dragover", (e) => { e.preventDefault(); $("main").classList.add("dropping"); });
window.addEventListener("dragleave", (e) => { if (!e.relatedTarget) $("main").classList.remove("dropping"); });
window.addEventListener("drop", (e) => { e.preventDefault(); $("main").classList.remove("dropping"); addFiles(e.dataTransfer.files); });
refresh();
setInterval(refresh, 5000);  // notices when it locks itself
