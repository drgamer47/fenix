// The "Watch" section of the camera panel. Frames go to Fenix on this PC only, while the switch is on.
"use strict";
(() => {
  const api = window.fenixCamera;
  const $ = (id) => document.getElementById(id);
  const video = $("video");
  const switches = ["on", "greet", "alert", "hide"];
  const pause = (ms) => new Promise((r) => setTimeout(r, ms));
  let current = {}, busy = false;

  function frame() {
    if (!video.videoWidth) return "";
    const canvas = document.createElement("canvas");
    canvas.width = Math.min(640, video.videoWidth);
    canvas.height = Math.round(canvas.width * video.videoHeight / video.videoWidth);
    canvas.getContext("2d").drawImage(video, 0, 0, canvas.width, canvas.height);
    return canvas.toDataURL("image/jpeg", 0.85).split(",")[1];
  }

  const say = (text) => ($("watchNote").textContent = text);

  function show(state) {
    if (!state || state.error) return say(state?.error || "Fenix isn't answering.");
    current = state;
    for (const key of switches) $("w-" + key).checked = state[key];
    $("w-on").disabled = !state.learned;
    $("w-away").value = String(state.away);
    $("learn").textContent = state.learned ? "Learn my face again" : "Learn my face";
    $("forget").hidden = !state.learned;
    $("test").disabled = !state.phone;
    $("watch").classList.toggle("active", state.on);
    $("watch").textContent = state.on ? "Watching" : "Watch";
    if (!state.on) say(state.learned ? "Off." : "Press Learn my face first.");
  }

  const send = (body) => api.presence(body).catch(() => ({ error: "Fenix isn't answering." }));

  $("watch").onclick = () => ($("watchBox").hidden = !$("watchBox").hidden);
  for (const key of switches) $("w-" + key).onchange = async () => show(await send({ set: { [key]: $("w-" + key).checked } }));
  $("w-away").onchange = async () => show(await send({ set: { away: Number($("w-away").value) } }));
  $("forget").onclick = async () => show(await send({ forget: true }));
  $("test").onclick = async () => {
    say("Sending...");
    const r = await send({ test: true });
    say(r.error || r.sent);
  };
  $("learn").onclick = async () => {
    $("learn").disabled = true;
    const shots = [];
    for (let i = 0; i < 8; i++) {
      say(`Look at the camera and turn your head a little... ${8 - i}`);
      await pause(700);
      shots.push(frame());
    }
    say("Learning...");
    const r = await send({ learn: shots.filter(Boolean) });
    $("learn").disabled = false;
    if (r.error) return say(r.error);
    show(r);
    say("Got it. Turn on Watching when you like.");
  };

  async function tick() {
    if (!current.on || busy || $("learn").disabled) return;
    const picture = frame();
    if (!picture) return;
    busy = true;
    const r = await send({ frame: picture });
    busy = false;
    if (r.error) say(r.error);
    else if (r.watching && current.on) say("Watching. I see: " + r.who + ".");
  }

  window.watching = () => !!current.on;  // for the thumbs up
  send({}).then(show);
  setInterval(tick, 1500);
})();
