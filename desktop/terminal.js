// The terminal view: draws what the shells print and sends back what is typed.
"use strict";
const api = window.fenixTerm;
const shells = {};
let active = "powershell";
const wait = (ms) => new Promise((r) => setTimeout(r, ms));

function create(shell) {
  const term = new Terminal({
    fontFamily: "Cascadia Mono, Consolas, monospace", fontSize: 13, cursorBlink: true, scrollback: 5000,
    theme: { background: "#0b0705", foreground: "#f6ece2", cursor: "#ff8a3d", selectionBackground: "#6b3a20" },
  });
  const fit = new FitAddon.FitAddon();
  term.loadAddon(fit);
  term.open(document.getElementById(shell));
  const s = (shells[shell] = { term, fit, replaying: false, queue: Promise.resolve() });
  const send = (data) => { s.queue = s.queue.then(() => api.call({ op: "write", shell, data })).catch(() => {}); };
  term.onData((data) => { if (!s.replaying) send(data); });  // replayed output must not "type" replies
  term.onResize(({ cols, rows }) => api.call({ op: "resize", shell, cols, rows }).catch(() => {}));
  term.attachCustomKeyEventHandler((e) => {
    if (!e.ctrlKey || e.altKey) return true;
    if (e.code === "KeyC" && term.hasSelection()) {  // with a selection Ctrl+C copies; without one it interrupts
      if (e.type === "keydown") { api.copy(term.getSelection()); term.clearSelection(); }
      return false;
    }
    if (e.code === "KeyV") return false;  // let the normal paste happen
    return true;
  });
  document.getElementById(shell).addEventListener("contextmenu", async (e) => {  // right-click: copy or paste
    e.preventDefault();
    if (term.hasSelection()) { api.copy(term.getSelection()); term.clearSelection(); }
    else term.paste(await api.paste());
  });
  fit.fit();
  follow(shell);
}

async function follow(shell) {
  const s = shells[shell];
  let known = "", offset = 0;
  for (;;) {
    let r;
    try { r = await api.call({ op: "read", shell, known, offset, cols: s.term.cols, rows: s.term.rows }); }
    catch { await wait(1500); continue; }
    if (r.fresh) {
      s.term.reset();
      s.replaying = true;
    }
    known = r.id; offset = r.offset;
    await new Promise((done) => s.term.write(r.data, done));
    s.replaying = false;
    if (!r.alive) {
      s.term.write("\r\n[shell closed: press Restart]\r\n");
      while (known === r.id) { await wait(500); if (s.restarted) { s.restarted = false; known = ""; } }
    }
  }
}

function show(shell) {
  active = shell;
  for (const b of document.querySelectorAll("[data-shell]")) b.classList.toggle("on", b.dataset.shell === shell);
  for (const el of document.querySelectorAll(".screen")) el.classList.toggle("on", el.id === shell);
  if (!shells[shell]) create(shell);
  shells[shell].fit.fit();
  shells[shell].term.focus();
}

for (const b of document.querySelectorAll("[data-shell]")) b.onclick = () => show(b.dataset.shell);
document.getElementById("clear").onclick = () => { shells[active].term.clear(); shells[active].term.focus(); };
document.getElementById("restart").onclick = async () => {
  await api.call({ op: "restart", shell: active }).catch(() => {});
  shells[active].restarted = true;
  shells[active].term.focus();
};
document.getElementById("close").onclick = () => api.hide();
window.addEventListener("resize", () => shells[active]?.fit.fit());
window.addEventListener("focus", () => shells[active]?.term.focus());
show("powershell");
