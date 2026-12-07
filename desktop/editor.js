// The code editor view: a file list, tabs and a CodeMirror editor. All file access goes through the desktop app,
// which only allows files inside the folder that was opened.
"use strict";
const api = window.fenixEditor;
const $ = (id) => document.getElementById(id);
const MODES = {
  py: "python", js: "javascript", mjs: "javascript", cjs: "javascript", ts: "text/typescript", json: "application/json",
  html: "htmlmixed", htm: "htmlmixed", xml: "xml", svg: "xml", css: "css", ps1: "powershell", psm1: "powershell",
  md: "markdown", sh: "shell", yml: "yaml", yaml: "yaml", c: "text/x-csrc", h: "text/x-csrc", cpp: "text/x-c++src",
  cs: "text/x-csharp", java: "text/x-java", sql: "sql",
};
let root = { path: "", artifacts: false };
let tabs = [];  // { rel, name, doc, saved (generation), mtime, gone, stale }
let current = null;

const cm = CodeMirror($("code"), {
  lineNumbers: true, matchBrackets: true, autoCloseBrackets: true, indentUnit: 4,
  extraKeys: { "Ctrl-S": () => save(), Tab: (c) => (c.somethingSelected() ? c.indentSelection("add") : c.execCommand("insertSoftTab")) },
});

const dirty = (t) => !t.doc.isClean(t.saved);
const status = (text) => { $("status").textContent = text; };

function ask(text, yes, no) {  // an in-page question: resolves "yes", "no" or "cancel"
  return new Promise((done) => {
    $("barText").textContent = text;
    $("barYes").textContent = yes;
    $("barNo").textContent = no;
    $("bar").classList.add("on");
    const answer = (a) => () => { $("bar").classList.remove("on"); done(a); };
    $("barYes").onclick = answer("yes");
    $("barNo").onclick = answer("no");
    $("barCancel").onclick = answer("cancel");
  });
}

let reportTimer = null;
function report() {  // lets Fenix know which file is open and what is highlighted
  clearTimeout(reportTimer);
  reportTimer = setTimeout(() => {
    api.call({ op: "report", rel: current?.rel || "", selection: current ? cm.getSelection().slice(0, 4000) : "",
               line: current ? cm.getCursor().line + 1 : 0, unsaved: tabs.filter(dirty).map((t) => t.rel) }).catch(() => {});
  }, 300);
}

function draw() {
  $("tabs").textContent = "";
  for (const t of tabs) {
    const el = document.createElement("div");
    el.className = "tab" + (t === current ? " on" : "");
    const name = document.createElement("span");
    name.textContent = (dirty(t) ? "● " : "") + t.name;
    const x = document.createElement("button");
    x.textContent = "×";
    x.title = "Close";
    x.onclick = (e) => { e.stopPropagation(); closeTab(t); };
    el.append(name, x);
    el.onclick = () => select(t);
    $("tabs").append(el);
  }
  $("code").classList.toggle("on", !!current);
  $("empty").style.display = current ? "none" : "";
  $("save").disabled = !current || !dirty(current);
  for (const row of document.querySelectorAll("#tree .file")) row.classList.toggle("on", row.dataset.rel === current?.rel);
}

function select(t) {
  current = t;
  draw();
  if (t) { cm.swapDoc(t.doc); cm.refresh(); cm.focus(); }
  report();
}

async function openFile(rel, name) {
  const existing = tabs.find((t) => t.rel === rel);
  if (existing) return select(existing);
  const r = await api.call({ op: "read", rel });
  if (r.error) return status(r.error);
  const ext = (rel.split(".").pop() || "").toLowerCase();
  const doc = new CodeMirror.Doc(r.text, MODES[ext] || null);
  const t = { rel, name: name || rel.split("/").pop(), doc, saved: doc.changeGeneration(), mtime: r.mtime };
  tabs.push(t);
  status(rel);
  select(t);
}

async function closeTab(t) {
  if (dirty(t)) {
    select(t);
    const answer = await ask(`${t.name} has unsaved changes.`, "Save and close", "Discard");
    if (answer === "cancel" || (answer === "yes" && !(await save(t)))) return;
  }
  tabs = tabs.filter((x) => x !== t);
  if (current === t) select(tabs[tabs.length - 1] || null);
  else draw();
}

async function save(t = current) {
  if (!t) return false;
  const generation = t.doc.changeGeneration();
  let r = await api.call({ op: "save", rel: t.rel, text: t.doc.getValue(), mtime: t.mtime });
  if (r.conflict) {
    if ((await ask(`${t.name} was changed by something else since you opened it.`, "Keep mine", "Load theirs")) !== "yes") {
      await reload(t);
      return false;
    }
    r = await api.call({ op: "save", rel: t.rel, text: t.doc.getValue(), mtime: t.mtime, force: true });
  }
  if (r.error) { status(r.error); return false; }
  t.mtime = r.mtime;
  t.saved = generation;
  t.stale = false;
  status("Saved " + t.rel);
  draw();
  report();
  return true;
}

async function reload(t) {
  const r = await api.call({ op: "read", rel: t.rel });
  if (r.error) return status(r.error);
  const cursor = t.doc.getCursor();
  t.doc.setValue(r.text);
  t.doc.setCursor(cursor);
  t.saved = t.doc.changeGeneration();
  t.mtime = r.mtime;
  t.stale = false;
  draw();
}

async function watch() {  // pick up changes made by Fenix or anything else
  for (const t of [...tabs]) {
    if ($("bar").classList.contains("on")) break;
    const r = await api.call({ op: "stat", rel: t.rel }).catch(() => null);
    if (!r || r.error || r.mtime === t.mtime || t.stale) continue;
    if (!dirty(t)) { await reload(t); status(t.rel + " was updated."); continue; }
    t.stale = true;  // ask once; saving still checks again
    select(t);
    const answer = await ask(`${t.name} changed on disk and you have unsaved edits.`, "Keep mine", "Load theirs");
    if (answer === "no") await reload(t);
  }
  setTimeout(watch, 1500);
}

async function list(rel, into, depth) {
  const r = await api.call({ op: "list", rel });
  if (r.error) return status(r.error);
  for (const item of r.items) {
    const row = document.createElement("div");
    row.className = "row " + (item.dir ? "dir" : "file");
    row.textContent = item.name;
    row.title = item.rel;
    row.dataset.rel = item.rel;
    row.style.marginLeft = depth * 12 + "px";
    into.append(row);
    if (!item.dir) { row.onclick = () => openFile(item.rel, item.name); continue; }
    const children = document.createElement("div");
    into.append(children);
    row.onclick = () => {
      if (row.classList.toggle("open")) list(item.rel, children, depth + 1);
      else children.textContent = "";
    };
  }
}

async function showRoot(r) {
  if (!r || !r.path) return;
  if (r.path !== root.path && tabs.some(dirty)) {
    if ((await ask("Switching folders closes your unsaved files.", "Discard them", "Stay here")) !== "yes") {
      await api.call({ op: "use", path: root.path, artifacts: root.artifacts });
      return;
    }
  }
  if (r.path !== root.path) { tabs = []; select(null); }
  root = r;
  $("where").textContent = r.artifacts ? "Artifacts Fenix built" : r.path;
  $("where").title = r.path;
  $("tree").textContent = "";
  await list("", $("tree"), 0);
  report();
}

$("openFolder").onclick = async () => showRoot(await api.call({ op: "choose" }));
$("artifacts").onclick = async () => showRoot(await api.call({ op: "artifacts" }));
$("save").onclick = () => save();
$("close").onclick = () => api.hide();
cm.on("change", () => draw());
cm.on("cursorActivity", report);
api.onShow((rel) => openFile(rel));
api.call({ op: "state" }).then(showRoot);
watch();
