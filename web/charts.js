// Tables and pictures in Fenix's replies.
//   ```chart  {"type": "bar"|"line"|"pie", "title", "labels": [...], "series": [{"name", "values": [...]}],
//              "prefix": "$", "suffix": " hrs"}
//   ```svg    a drawing or diagram, shown as an image (so nothing inside it can run)
// Charts are built from the numbers with DOM calls; text from Claude only ever goes in as textContent.
(function () {
  "use strict";
  // Colour-blind-safe order, checked against Fenix's dark card colour.
  const COLORS = ["#338ced", "#e76624", "#00a888", "#d28e05", "#e24d8b", "#0aac23", "#9887ef", "#eb6263"];
  const NS = "http://www.w3.org/2000/svg";
  const W = 700, H = 300;

  const el = (tag, attrs = {}, text) => {
    const n = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs)) n.setAttribute(k, v);
    if (text !== undefined) n.textContent = text;
    return n;
  };
  const s = (tag, attrs = {}, text) => {
    const n = document.createElementNS(NS, tag);
    for (const [k, v] of Object.entries(attrs)) n.setAttribute(k, v);
    if (text !== undefined) n.textContent = text;
    return n;
  };
  const short = (t, n) => (t.length > n ? t.slice(0, n - 1) + "…" : t);

  function parse(text) {
    const spec = JSON.parse(text);
    const labels = (spec.labels || []).map(String);
    let series = (spec.series || []).map((x) => ({
      name: String(x.name || ""), values: labels.map((_, i) => (Number.isFinite(+x.values?.[i]) && x.values[i] !== null ? +x.values[i] : null)),
    }));
    if (!["bar", "line", "pie"].includes(spec.type) || !labels.length || !series.length) throw new Error("not a chart");
    if (labels.length > 60 || series.length > COLORS.length) throw new Error("too much for one chart");
    const prefix = String(spec.prefix || ""), suffix = String(spec.suffix || "");
    const num = (v, compact) => (v < 0 ? "-" : "") + prefix +
      new Intl.NumberFormat("en-US", compact && Math.abs(v) >= 10000 ? { notation: "compact" } : { maximumFractionDigits: 2 })
        .format(Math.abs(v)) + suffix;
    return { type: spec.type, title: String(spec.title || ""), labels, series, num };
  }

  // Round steps (1, 2, 5 × 10ⁿ) covering min..max, always including zero.
  function scale(min, max) {
    min = Math.min(0, min); max = Math.max(0, max);
    const raw = (max - min || 1) / 4, mag = 10 ** Math.floor(Math.log10(raw));
    const step = [1, 2, 5, 10].map((m) => m * mag).find((v) => v >= raw);
    const lo = Math.floor(min / step) * step, hi = Math.ceil(max / step) * step || step;
    const ticks = [];
    for (let v = lo; v <= hi + step / 2; v += step) ticks.push(+v.toFixed(10));
    return { lo, hi, ticks };
  }

  function tooltip(box) {
    const tip = el("div", { class: "viz-tip" });
    tip.hidden = true;
    box.appendChild(tip);
    return (target, text) => {
      target.addEventListener("pointermove", (e) => {
        const r = box.getBoundingClientRect();
        tip.hidden = false; tip.textContent = text;
        tip.style.left = Math.min(e.clientX - r.left + 12, r.width - tip.offsetWidth - 4) + "px";
        tip.style.top = e.clientY - r.top - 30 + "px";
      });
      target.addEventListener("pointerleave", () => (tip.hidden = true));
    };
  }

  function plot(c, hover) {
    const all = c.series.flatMap((x) => x.values).filter((v) => v !== null);
    if (!all.length) throw new Error("no numbers");
    const { lo, hi, ticks } = scale(Math.min(...all), Math.max(...all));
    const left = 62, right = 16, top = 20, bottom = lo < 0 ? 46 : 30;  // room for labels under negative bars
    const w = W - left - right, h = H - top - bottom;
    const y = (v) => top + h - ((v - lo) / (hi - lo)) * h;
    const band = w / c.labels.length;
    const x = (i) => left + band * (i + 0.5);
    const svg = s("svg", { viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": c.title || "chart" });
    for (const t of ticks) {
      svg.appendChild(s("line", { x1: left, x2: W - right, y1: y(t), y2: y(t), class: t === 0 ? "viz-base" : "viz-grid" }));
      svg.appendChild(s("text", { x: left - 8, y: y(t) + 4, "text-anchor": "end" }, c.num(t, true)));
    }
    const every = Math.ceil(c.labels.length / 12);  // thin out crowded axis labels
    c.labels.forEach((label, i) => {
      if (i % every === 0) svg.appendChild(s("text", { x: x(i), y: H - 9, "text-anchor": "middle" },
        short(label, Math.max(4, Math.floor((band * every) / 7)))));
    });
    const name = (series, i) => `${c.labels[i]}${series.name && c.series.length > 1 ? " · " + series.name : ""}: ${c.num(series.values[i])}`;

    if (c.type === "bar") {
      const n = c.series.length, bw = Math.max(2, Math.min(24, (band * 0.8) / n - 2));
      c.series.forEach((series, k) => series.values.forEach((v, i) => {
        if (v === null) return;
        const bx = x(i) - (n * (bw + 2)) / 2 + k * (bw + 2) + 1;
        const y0 = y(0), y1 = y(v), r = Math.min(4, bw / 2, Math.abs(y1 - y0)), d = v >= 0 ? 1 : -1;
        const bar = s("path", { fill: COLORS[k],  // rounded at the data end, square on the baseline
          d: `M${bx} ${y0}V${y1 + r * d}Q${bx} ${y1} ${bx + r} ${y1}H${bx + bw - r}Q${bx + bw} ${y1} ${bx + bw} ${y1 + r * d}V${y0}Z` });
        hover(bar, name(series, i));
        svg.appendChild(bar);
        if (n === 1 && c.labels.length <= 12 && band >= 48) {
          svg.appendChild(s("text", { x: bx + bw / 2, y: v >= 0 ? y1 - 6 : y1 + 14, "text-anchor": "middle", class: "viz-value" }, c.num(v, true)));
        }
      }));
    } else {
      c.series.forEach((series, k) => {
        let d = "", pen = false;
        series.values.forEach((v, i) => {
          if (v === null) { pen = false; return; }
          d += `${pen ? "L" : "M"}${x(i)} ${y(v)}`; pen = true;
        });
        svg.appendChild(s("path", { d, fill: "none", stroke: COLORS[k], "stroke-width": 2, "stroke-linejoin": "round" }));
        series.values.forEach((v, i) => {
          if (v === null) return;
          const dot = s("circle", { cx: x(i), cy: y(v), r: 4, fill: COLORS[k], class: "viz-dot" });
          hover(dot, name(series, i));
          svg.appendChild(dot);
        });
      });
    }
    return svg;
  }

  // Part of a whole: a ring of at most 6 slices, with the amounts written in the legend.
  function pie(c, hover) {
    let parts = c.labels.map((label, i) => ({ label, v: c.series[0].values[i] })).filter((p) => p.v > 0);
    if (!parts.length) throw new Error("no numbers");
    if (parts.length > 6) {
      parts.sort((a, b) => b.v - a.v);
      parts = [...parts.slice(0, 5), { label: "Other", v: parts.slice(5).reduce((t, p) => t + p.v, 0) }];
    }
    const total = parts.reduce((t, p) => t + p.v, 0);
    const svg = s("svg", { viewBox: "0 0 220 220", class: "viz-pie", role: "img", "aria-label": c.title || "chart" });
    let at = -Math.PI / 2;
    const point = (a, r) => `${110 + r * Math.cos(a)} ${110 + r * Math.sin(a)}`;
    parts.forEach((p, i) => {
      const sweep = Math.min((p.v / total) * Math.PI * 2, Math.PI * 2 - 0.001), to = at + sweep, big = sweep > Math.PI ? 1 : 0;
      const slice = s("path", { fill: COLORS[i], class: "viz-slice",
        d: `M${point(at, 100)}A100 100 0 ${big} 1 ${point(to, 100)}L${point(to, 60)}A60 60 0 ${big} 0 ${point(at, 60)}Z` });
      hover(slice, `${p.label}: ${c.num(p.v)} (${Math.round((p.v / total) * 100)}%)`);
      svg.appendChild(slice);
      p.share = Math.round((p.v / total) * 100);
      at = to;
    });
    return { svg, legend: parts.map((p) => `${p.label}: ${c.num(p.v)} (${p.share}%)`) };
  }

  function legend(names) {
    const box = el("div", { class: "viz-legend" });
    names.forEach((name, i) => {
      const item = el("span");
      item.appendChild(el("i", { style: `background:${COLORS[i]}` }));
      item.appendChild(document.createTextNode(name));
      box.appendChild(item);
    });
    return box;
  }

  function numbers(c) {
    const table = el("table");
    const head = table.insertRow();
    ["", ...c.series.map((x) => x.name || "Value")].forEach((t) => head.appendChild(el("th", {}, t)));
    c.labels.forEach((label, i) => {
      const row = table.insertRow();
      row.appendChild(el("td", {}, label));
      c.series.forEach((x) => row.appendChild(el("td", {}, x.values[i] === null ? "–" : c.num(x.values[i]))));
    });
    const details = el("details");
    details.appendChild(el("summary", {}, "Show numbers"));
    const wrap = el("div", { class: "table-wrap" });
    wrap.appendChild(table);
    details.appendChild(wrap);
    return details;
  }

  function chart(box, text) {
    const c = parse(text);
    if (c.title) box.appendChild(el("div", { class: "viz-title" }, c.title));
    const hover = tooltip(box);
    if (c.type === "pie") {
      const { svg, legend: names } = pie(c, hover);
      const row = el("div", { class: "viz-row" });
      row.append(svg, legend(names));
      box.appendChild(row);
    } else {
      box.appendChild(plot(c, hover));
      if (c.series.length > 1) box.appendChild(legend(c.series.map((x) => x.name)));
    }
    box.appendChild(numbers(c));
  }

  function drawing(box, text) {
    let svg = text.trim();
    if (!svg.startsWith("<svg") && !svg.startsWith("<?xml")) throw new Error("not a drawing");
    if (!/<svg[^>]*\sxmlns=/.test(svg)) svg = svg.replace("<svg", `<svg xmlns="${NS}"`);
    const img = el("img", { alt: "Drawing from Fenix", src: "data:image/svg+xml;charset=utf-8," + encodeURIComponent(svg) });
    img.onerror = () => fallback(box, text);
    box.appendChild(img);
  }

  function fallback(box, text) {
    box.textContent = "";
    box.appendChild(el("pre")).appendChild(el("code", {}, text));
  }

  // Turn the placeholders markdown() left behind into charts and drawings.
  window.renderVisuals = function (root) {
    for (const box of root.querySelectorAll("[data-visual]")) {
      const text = box.dataset.source;
      try {
        (box.dataset.visual === "chart" ? chart : drawing)(box, text);
      } catch {
        fallback(box, text);  // show what was sent rather than nothing
      }
      delete box.dataset.source;
    }
  };
})();
