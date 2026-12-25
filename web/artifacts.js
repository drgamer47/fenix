// The artifact panel. Each artifact runs in a sealed frame: scripts only, an opaque origin (so it can't read
// Fenix's page or token) and a policy that blocks every network request. It talks to Fenix through postMessage,
// and only to save its own data.
(function () {
  "use strict";
  const POLICY = "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data:; " +
    "media-src data:; font-src data:; form-action 'none'; base-uri 'none'";
  const BASE_STYLE = "html{color-scheme:dark}body{margin:0;padding:16px;background:#160f0b;color:#f6ece2;" +
    "font:15px 'Segoe UI',system-ui,sans-serif}button,input,select,textarea{font:inherit}";
  let current = null, saveTimer = null, pending = null, emptyText = "";

  const $ = (id) => document.getElementById(id);
  const frame = () => $("artFrame");

  function page(artifact) {
    const data = JSON.stringify(artifact.data ?? null).replace(/</g, "\\u003c");
    const bridge = `window.fenix={data:${data},save(d){this.data=d;parent.postMessage({fenixSave:d},"*")}};`;
    return `<!DOCTYPE html><meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="${POLICY}">` +
      `<style>${BASE_STYLE}</style><script>${bridge}<\/script><body>${artifact.html}`;  // body open, so scripts can use document.body
  }

  async function flush() {  // send the newest saved data to Fenix
    clearTimeout(saveTimer);
    if (!pending) return;
    const body = pending;
    pending = null;
    await window.fenixApi("/api/artifacts/data", body).catch(() => {});
  }

  async function fillList(selected) {
    let items = [];
    try { items = (await window.fenixApi("/api/artifacts")).items; } catch { items = null; }
    if (!items) return null;  // no answer, which is not the same as having none
    const list = $("artList");
    list.textContent = "";
    for (const item of items) list.add(new Option(item.title, item.id, false, item.id === selected));
    return items;
  }

  async function open(id) {
    // If Fenix just changed this artifact, what's waiting here is older than what he saved.
    if (pending && pending.id === id) { clearTimeout(saveTimer); pending = null; } else await flush();
    document.body.classList.add("art-open");
    const items = await fillList(id);
    emptyText = emptyText || $("artEmpty").textContent;
    $("artEmpty").textContent = items ? emptyText
      : "Fenix isn't responding. Quit it from the tray icon and open it again; your artifacts are still saved.";
    id = items ? id || items[0]?.id : null;
    $("artEmpty").hidden = !!id;
    frame().hidden = !id;
    $("artDelete").disabled = !id;
    current = null;
    if (!id) return;
    const artifact = await window.fenixApi("/api/artifacts?id=" + encodeURIComponent(id)).catch(() => null);
    if (!artifact || !artifact.html) return;
    current = artifact.id;
    frame().srcdoc = page(artifact);
  }

  function close() {
    flush();
    document.body.classList.remove("art-open");
    frame().srcdoc = "";
    current = null;
  }

  window.addEventListener("message", (e) => {
    if (!current || e.source !== frame().contentWindow || !e.data || !("fenixSave" in e.data)) return;
    pending = { id: current, data: e.data.fenixSave };
    clearTimeout(saveTimer);
    saveTimer = setTimeout(flush, 400);
  });

  const refresh = (id) => { if (current === id) open(id); };  // its code was edited
  window.fenixArtifacts = { open, close, flush, refresh };
  $("artOpen").onclick = () => (document.body.classList.contains("art-open") ? close() : open());
  $("artClose").onclick = close;
  $("artList").onchange = (e) => open(e.target.value);
  $("artDelete").onclick = async () => {
    if (!current || !confirm("Delete this artifact for good?")) return;
    pending = null;
    await window.fenixApi("/api/artifacts/delete", { id: current });
    open();
  };
})();
