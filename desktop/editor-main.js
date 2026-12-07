// File access for the code editor view. Every request is limited to the folder the user opened.
const fs = require("fs");
const path = require("path");

const SKIP = new Set([".git", "node_modules", ".venv", "__pycache__", "dist", "build"]);
const MAX_BYTES = 2 * 1024 * 1024;

module.exports = function createFiles(dataDir) {
  const SETTINGS = path.join(dataDir, "editor.json");
  const ARTIFACTS = path.join(dataDir, "artifacts");
  let root = "";
  try {
    const saved = JSON.parse(fs.readFileSync(SETTINGS, "utf8")).folder;
    if (saved && fs.statSync(saved).isDirectory()) root = saved;
  } catch {}

  function use(folder) {
    root = folder;
    try { fs.writeFileSync(SETTINGS, JSON.stringify({ folder })); } catch {}
    return state();
  }
  const state = () => ({ path: root, artifacts: !!root && path.resolve(root) === path.resolve(ARTIFACTS) });

  // The real location of `rel`, refusing anything that leads outside the open folder (including through links).
  function inside(rel) {
    if (!root) throw new Error("No folder is open.");
    const base = fs.realpathSync(root);
    const full = fs.realpathSync(path.resolve(base, String(rel || ".")));
    const within = path.relative(base, full);
    if (within.startsWith("..") || path.isAbsolute(within)) throw new Error("That is outside the open folder.");
    return full;
  }

  function titles() {  // artifact files are named by id; show their titles
    try { return Object.fromEntries(JSON.parse(fs.readFileSync(path.join(dataDir, "artifacts.json"), "utf8")).map((a) => [a.id + ".html", a.title])); }
    catch { return {}; }
  }

  function list(rel) {
    const dir = inside(rel);
    const names = state().artifacts ? titles() : {};
    const items = fs.readdirSync(dir, { withFileTypes: true })
      .filter((d) => (d.isDirectory() ? !SKIP.has(d.name) : d.isFile()))
      .map((d) => ({ name: names[d.name] || d.name, rel: (rel ? rel + "/" : "") + d.name, dir: d.isDirectory() }))
      .sort((a, b) => b.dir - a.dir || a.name.localeCompare(b.name));
    return { items: items.slice(0, 2000) };
  }

  function content(full) {
    const info = fs.statSync(full);
    if (info.size > MAX_BYTES) throw new Error("That file is too big for the editor.");
    const bytes = fs.readFileSync(full);
    if (bytes.includes(0)) throw new Error("That isn't a text file.");
    let text;
    try { text = new TextDecoder("utf-8", { fatal: true, ignoreBOM: true }).decode(bytes); }
    catch { throw new Error("That file isn't UTF-8 text, so saving it here could damage it."); }
    return { text, mtime: info.mtimeMs };
  }

  function read(rel) {
    const { text, mtime } = content(inside(rel));
    return { text: text.replace(/^﻿/, "").replace(/\r\n/g, "\n"), mtime };
  }

  function save(rel, text, mtime, force) {
    const full = inside(rel);
    const before = content(full);
    if (!force && before.mtime !== mtime) return { conflict: true };
    let out = String(text);
    if (before.text.includes("\r\n")) out = out.replace(/\n/g, "\r\n");  // keep the file's own line endings
    if (before.text.startsWith("﻿")) out = "﻿" + out;
    fs.writeFileSync(full, out, "utf8");
    return { mtime: fs.statSync(full).mtimeMs };
  }

  // The path inside the open folder for an absolute path, or "" if it is elsewhere.
  function relative(absolute) {
    if (!root) return "";
    try {
      const within = path.relative(fs.realpathSync(root), fs.realpathSync(absolute));
      return within && !within.startsWith("..") && !path.isAbsolute(within) ? within.split(path.sep).join("/") : "";
    } catch { return ""; }
  }

  return {
    state, use, list, read, save, relative,
    stat: (rel) => ({ mtime: fs.statSync(inside(rel)).mtimeMs }),
    artifacts: () => { fs.mkdirSync(ARTIFACTS, { recursive: true }); return use(ARTIFACTS); },
    absolute: (rel) => (rel ? path.join(root, rel) : ""),
  };
};
