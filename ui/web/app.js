"use strict";
/* JARVIS HUD front end: polls the local server for state, animates everything at display rate. */
const $ = (id) => document.getElementById(id);
const TAU = Math.PI * 2;
const clamp = (v, a = 0, b = 1) => Math.max(a, Math.min(b, v));
const lerp = (a, b, k) => a + (b - a) * k;
const ease = (dt, rate) => 1 - Math.exp(-dt * rate);

/* ---------------------------------------------------------------- link to Python */
const params = new URLSearchParams(location.search);
if (params.get("k")) { sessionStorage.setItem("k", params.get("k")); history.replaceState(null, "", "/"); }
const KEY = sessionStorage.getItem("k") || "";
async function api(path, body) {
  const r = await fetch(path, { method: body === undefined ? "GET" : "POST", headers: { "X-Jarvis-Key": KEY, "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body) });
  if (!r.ok) throw new Error(r.status);
  return r.json();
}
let S = null, failures = 0, lostSince = 0;
async function poll() {
  try {
    S = await api("/api/state");
    failures = 0; lostSince = 0; $("lost").classList.remove("on");
    render(S);
  } catch (e) {
    if (++failures >= 6) {
      if (!lostSince) lostSince = performance.now();
      $("lost").classList.add("on");
      if (performance.now() - lostSince > 20000) window.close();
    }
  }
  setTimeout(poll, document.hidden ? 800 : camIsOpen() ? 350 : S && S.state !== "idle" ? 60 : 250);
}

/* ---------------------------------------------------------------- state -> DOM */
const STATE_NAME = { idle: "Standing by", listening: "Listening", thinking: "Working", speaking: "Speaking", error: "Problem" };
const ACCENT = { idle: [105, 191, 218], listening: [148, 175, 82], thinking: [227, 199, 102], speaking: [255, 190, 110], error: [229, 103, 79] };
const acc = { cur: [105, 191, 218], goal: [105, 191, 218] };
const shown = {};                       // last text written per element, to avoid pointless DOM writes
function setText(id, text) { text = String(text); if (shown[id] !== text) { shown[id] = text; $(id).textContent = text; } }
function pip(id, cls) { const e = $(id); if (shown[id + "p"] !== cls) { shown[id + "p"] = cls; e.className = "pip " + cls; } }
const tw = {};                          // numbers that glide to their target
function tween(id, target, fmt) { tw[id] = tw[id] || { v: target, t: target, fmt }; tw[id].t = target; tw[id].fmt = fmt; }

let renderedSigs = [], renderedFeed = "", provSig = "", logReady = false;
function render(s) {
  acc.goal = ACCENT[s.state] || ACCENT.idle;
  const name = STATE_NAME[s.state] || s.state;
  setText("vState", name); setText("vStateBig", name); setText("vCaption", s.caption || "\u00a0");
  pip("pipState", s.state === "idle" ? "off" : s.state === "error" ? "warn" : "on");
  setText("vAi", s.ai.label || "-"); setText("vModel", s.ai.model || "-");
  setText("vBrandModel", (s.ai.model || "").toUpperCase()); setText("vProv", (s.ai.label || "").toUpperCase());
  setText("vStt", (s.stt || "-").toUpperCase());
  setText("vWake", s.wake ? "Armed" : "Off"); pip("pipWake", s.wake ? "on" : "warn");
  setText("vConv", s.conversation ? "Open mic" : "Off"); pip("pipConv", s.conversation ? "on" : "off");
  setText("coreTag", s.ai.status && s.ai.status !== "ready" ? s.ai.status.toUpperCase() : "CORE 01");
  setText("vDate", s.date);
  setDigits(s.now);
  $("btnMic").classList.toggle("rec", s.recording);
  $("kCap").classList.toggle("on", s.capsule);

  tween("bCpu", s.cpu, (v) => v.toFixed(0) + "<small>%</small>");
  tween("bRam", s.ram, (v) => v.toFixed(0) + "<small>%</small>");
  setBar("mVol", "oVol", s.volume); setBar("mBri", "oBri", s.brightness);
  const down = Math.min(100, Math.log10(1 + s.down) / 6.5 * 100);
  $("mDown").style.width = down + "%"; setText("oDown", fmtRate(s.down));
  setText("vNet", fmtRate(s.down) + "  /  " + fmtRate(s.up));
  setText("vSttLat", s.stt_latency == null ? "-" : s.stt_latency.toFixed(2) + " s");
  setText("vReplyLat", s.reply_latency == null ? "-" : s.reply_latency.toFixed(2) + " s");
  setText("vOk", s.tasks_ok); setText("vFail", s.tasks_fail);
  $("hexBad").classList.toggle("bad", s.tasks_fail > 0);

  renderLog(s); renderFeed(s);
  $("ask").classList.toggle("open", !!s.confirm); if (s.confirm) setText("askText", s.confirm);
  showName(s.assistant);
  if (s.open_panel === "help") openHelp();
  if (s.open_panel === "ai") openAi();
  if (s.open_panel === "voice") openVoice();
  if (s.open_panel === "camera") openCamera();
  renderCamera(s.camera);
  renderVoice(s.voice);
  
  const sig = JSON.stringify(s.providers);
  if (sig !== provSig) { provSig = sig; renderProviders(s.providers); }
}
function fmtRate(b) { return b > 1048576 ? (b / 1048576).toFixed(1) + " MB/s" : b > 1024 ? (b / 1024).toFixed(0) + " KB/s" : b.toFixed(0) + " B/s"; }
function setBar(barId, outId, v) {
  const bar = $(barId); bar.style.width = (v == null ? 0 : clamp(v, 0, 100)) + "%"; setText(outId, v == null ? "n/a" : v + "%");
}
function setDigits(t) {
  if (shown.digits === t) return; shown.digits = t;
  const box = $("digits"); box.innerHTML = "";
  const before = shown.digitsPrev || "";
  [...t].forEach((ch, i) => { const d = document.createElement("div"); d.className = "digit" + (ch === ":" ? " sep" : "") + (before && before[i] !== ch ? " tick" : ""); d.textContent = ch; box.appendChild(d); });
  shown.digitsPrev = t;
}
function lineEl(l, animate) {
  const d = document.createElement("div"); d.className = "ln " + l.cls; if (!animate) d.style.animation = "none";
  const t = document.createElement("time"); t.textContent = l.t.slice(0, 5);
  const sp = document.createElement("span"); sp.textContent = l.text;
  if (l.text.endsWith("mobile app ⋯")) {       /* small text link straight to the app page */
    sp.textContent = l.text.slice(0, -1);
    const go = document.createElement("a"); go.className = "applink"; go.href = "#"; go.textContent = "⋯ Get the app";
    go.onclick = (e) => { e.preventDefault(); window.showMobileApp?.(); };
    sp.append(go);
  }
  d.append(t, sp); return d;
}
function renderLog(s) {
  const log = $("log"), sigs = s.lines.map((l) => l.t + "|" + l.who + "|" + l.text);
  const stick = log.scrollHeight - log.scrollTop - log.clientHeight < 60;
  const last = renderedSigs.length ? sigs.lastIndexOf(renderedSigs[renderedSigs.length - 1]) : -1;
  let changed = false;
  $("logEmpty").hidden = s.lines.length > 0 || !!s.partial;
  if (renderedSigs.length && last >= 0 && sigs.length >= renderedSigs.length - 59) {
    const fresh = s.lines.slice(last + 1);
    if (fresh.length) { for (const l of fresh) { log.insertBefore(lineEl(l, true), $("partialLine")); if (logReady && (l.cls === "sys" || l.cls === "err")) toast(l.text.replace(" ⋯", ""), l.cls); } changed = true; }
  } else if (sigs.join("\n") !== renderedSigs.join("\n")) {
    log.innerHTML = ""; for (const l of s.lines) log.appendChild(lineEl(l, false)); changed = true;
  }
  renderedSigs = sigs;
  let p = $("partialLine");
  if (s.partial) {
    if (!p) { p = document.createElement("div"); p.id = "partialLine"; p.className = "ln jarvis partial"; p.innerHTML = "<time></time><span></span>"; log.appendChild(p); }
    p.lastChild.textContent = s.partial; changed = true;
  } else if (p) p.remove();
  while (log.children.length > 90) log.firstChild.remove();
  setText("lineCount", s.lines.length + (s.lines.length === 1 ? " LINE" : " LINES")); logReady = true;
  if (changed && stick) log.scrollTop = log.scrollHeight;
}
function renderFeed(s) {
  const sig = JSON.stringify(s.feed); if (sig === renderedFeed) return; renderedFeed = sig;
  const box = $("feed"); box.innerHTML = "";
  for (const f of s.feed.slice(0, 7)) {
    const d = document.createElement("div"); d.className = "task " + f.status;
    d.innerHTML = '<i class="d"></i><span></span><time></time>';
    d.children[1].textContent = f.label; d.children[2].textContent = f.t.slice(0, 5); box.appendChild(d);
  }
}

/* ---------------------------------------------------------------- AI core panel */
function syncModal() { document.body.classList.toggle("modal-open", !!document.querySelector(".modal.open")); }
function openAi() { $("aiModal").classList.add("open"); syncModal(); }
function closeAi() { $("aiModal").classList.remove("open"); $("akKey").value = ""; syncModal(); }
function note(text, cls) { const n = $("akNote"); n.textContent = text; n.className = "note " + (cls || ""); }
function renderProviders(list) {
  const box = $("provList"); box.innerHTML = "";
  for (const p of list) {
    const card = document.createElement("div"); card.className = "prov" + (p.active ? " active" : "");
    const head = document.createElement("header");
    const h3 = document.createElement("h3"); h3.textContent = p.name; const small = document.createElement("small"); small.textContent = p.model; h3.appendChild(small);
    head.appendChild(h3);
    if (p.slots.length) {
      const main = document.createElement("button"); main.className = "pill " + (p.active ? "cur" : "go"); main.textContent = p.active ? "Main AI" : "Make main";
      if (!p.active) main.onclick = () => act("/api/provider", { provider: p.name }); head.appendChild(main);
    }
    card.appendChild(head);
    if (!p.slots.length) { const e = document.createElement("div"); e.className = "slot"; e.innerHTML = "<code>no key stored</code>"; card.appendChild(e); }
    for (const sl of p.slots) {
      const row = document.createElement("div"); row.className = "slot";
      const code = document.createElement("code"); code.textContent = "slot " + sl.slot + "   " + sl.masked; row.appendChild(code);
      const use = document.createElement("button"); use.className = "pill " + (sl.active ? "cur" : "go"); use.textContent = sl.active ? "In use" : "Use";
      if (!sl.active) use.onclick = () => act("/api/provider", { provider: p.name, slot: sl.slot });
      const del = document.createElement("button"); del.className = "pill del"; del.textContent = "Remove";
      del.onclick = () => act("/api/delkey", { provider: p.name, slot: sl.slot });
      row.append(use, del); card.appendChild(row);
    }
    box.appendChild(card);
  }
  const sel = $("akSlot"), keep = sel.value;
  sel.innerHTML = '<option value="new">Add new key</option><option value="">Replace current</option>';
  for (let i = 1; i <= 50; i++) { const o = document.createElement("option"); o.value = i; o.textContent = "Slot " + i; sel.appendChild(o); }
  sel.value = keep;
}
function toast(text, kind) {
  const box = $("toasts"), t = document.createElement("div"); t.className = "toast " + (kind || "");
  t.textContent = String(text).slice(0, 140); box.appendChild(t);
  while (box.children.length > 3) box.firstChild.remove();
  setTimeout(() => { t.classList.add("out"); setTimeout(() => t.remove(), 450); }, 3600);
}
async function act(path, body) {
  try { const r = await api(path, body); if (r && r.message) note(r.message, r.ok ? "ok" : "err"); } catch (e) { note("That didn't work.", "err"); }
}

/* ---------------------------------------------------------------- hands (camera gestures) panel */
let camSig = "", camUrlShown = false, camWantStart = false;
const camIsOpen = () => $("camModal").classList.contains("open");
function openCamera() {
  $("camModal").classList.add("open"); document.body.classList.add("cam-open"); syncModal(); camSig = "";
  if (S && !S.camera.cameras.length && !S.camera.probing && !S.camera.running && !camWantStart) api("/api/camera/list", {}).catch(() => {});
  handLoop(); overlayWake();
}
/* the Hands button and F7: open the view and switch the camera on */
function showCamera() {
  const c = S && S.camera;
  camWantStart = !!(c && c.libs && c.model && !c.running && !c.connecting);
  openCamera();
  if (camWantStart) api("/api/camera/start", {}).then((r) => { if (!r.ok) note2("camMsg", r.message, "err"); }).catch(() => {}).finally(() => { camWantStart = false; });
}
function closeCamera() {
  $("camModal").classList.remove("open"); document.body.classList.remove("cam-open"); syncModal();
  clearTimeout(handTimer); stopStream(); H2.target = null;
}

/* live video: one continuous stream */
function startStream() {
  const img = $("camImg"); if (img.getAttribute("src") || document.hidden) return;
  img.onerror = () => { stopStream(); };                                        // the next hand reading reconnects
  img.src = "/api/camera/stream?k=" + encodeURIComponent(KEY) + "&t=" + Date.now();
}
function stopStream() { const img = $("camImg"); img.onerror = null; img.removeAttribute("src"); img.hidden = true; }

/* hand readings, about 25 a second while the view is open */
let handTimer = null, handBusy = false;
const H2 = { target: null, cur: null, info: {}, alpha: 0, raf: 0, last: 0 };
async function handLoop() {
  clearTimeout(handTimer);
  if (!camIsOpen() || handBusy) return;
  handBusy = true; let wait = 250;
  try {
    const d = document.hidden ? null : await api("/api/camera/hand");
    if (d && d.running && camIsOpen()) {
      wait = 40; startStream();
      const img = $("camImg");
      if (img.naturalWidth) { img.hidden = false; $("camEmpty").hidden = true; $("camView").style.setProperty("--ar", img.naturalWidth / img.naturalHeight); }
      H2.info = d; H2.target = d.points.length === 21 ? d.points : null;
      setText("camLabel", H2.target ? (d.gesture === "none" ? "Hand found" : d.label) : "No hand"); setText("camFps", "tracking " + d.fps + " fps");
      overlayWake();
    } else { stopStream(); H2.target = null; $("camEmpty").hidden = false; overlayWake(); }
  } catch (e) { wait = 600; }
  handBusy = false;
  if (camIsOpen()) handTimer = setTimeout(handLoop, wait);
}
document.addEventListener("visibilitychange", () => { if (document.hidden) stopStream(); });

/* the lines over the hand: drawn here at screen resolution and eased between readings */
const BONES = [[0, 1, 2, 3, 4], [0, 5, 6, 7, 8], [9, 10, 11, 12], [13, 14, 15, 16], [0, 17, 18, 19, 20], [5, 9, 13, 17]];
const TIPS = [4, 8, 12, 16, 20];
function overlayWake() { if (!H2.raf) { H2.last = performance.now(); H2.raf = requestAnimationFrame(overlay); } }
function overlay(now) {
  H2.raf = 0;
  const cv3 = $("camOverlay"), w = cv3.clientWidth, h = cv3.clientHeight, d = Math.min(window.devicePixelRatio || 1, 2);
  if (cv3.width !== Math.round(w * d) || cv3.height !== Math.round(h * d)) { cv3.width = Math.round(w * d); cv3.height = Math.round(h * d); }
  const c = cv3.getContext("2d"); c.setTransform(d, 0, 0, d, 0, 0); c.clearRect(0, 0, w, h);
  const dt = clamp((now - H2.last) / 1000, .001, .1); H2.last = now;
  const t = H2.target;
  if (t) H2.cur = !H2.cur || H2.alpha < .05 ? t.map((p) => p.slice()) : H2.cur.map((p, i) => [lerp(p[0], t[i][0], ease(dt, 30)), lerp(p[1], t[i][1], ease(dt, 30))]);
  H2.alpha = lerp(H2.alpha, t ? 1 : 0, ease(dt, 14));
  if (!camIsOpen() || !H2.cur || (!t && H2.alpha < .02)) { c.clearRect(0, 0, w, h); H2.alpha = 0; return; }
  drawHand(c, H2.cur.map((p) => [p[0] * w, p[1] * h]), w, h, H2.info, H2.alpha);
  H2.raf = requestAnimationFrame(overlay);
}
function drawHand(c, pts, w, h, info, alpha) {
  const unit = clamp(Math.hypot(pts[9][0] - pts[0][0], pts[9][1] - pts[0][1]) / 90, .6, 1.8);   // weight follows hand size
  const known = info.gesture && info.gesture !== "none", main = info.pinch ? "#94af52" : known ? "#ffd88c" : "#69bfda";
  c.globalAlpha = alpha; c.lineCap = c.lineJoin = "round";
  const bones = new Path2D();
  for (const chain of BONES) { bones.moveTo(...pts[chain[0]]); for (const i of chain.slice(1)) bones.lineTo(...pts[i]); }
  c.strokeStyle = "rgba(3,8,12,.55)"; c.lineWidth = 5 * unit; c.stroke(bones);      // dark edge keeps lines readable on any background
  c.strokeStyle = main; c.lineWidth = 2 * unit; c.stroke(bones);
  pts.forEach(([x, y], i) => {
    const tip = TIPS.includes(i), r = (tip ? 4.2 : 3) * unit;
    c.beginPath(); c.arc(x, y, r, 0, TAU); c.fillStyle = "#071016"; c.fill(); c.lineWidth = 1.5 * unit; c.strokeStyle = main; c.stroke();
    c.beginPath(); c.arc(x, y, r * .4, 0, TAU); c.fillStyle = "#fff"; c.fill();
    if (tip) { c.beginPath(); c.arc(x, y, r + 3.5 * unit, 0, TAU); c.lineWidth = 1; c.globalAlpha = alpha * .45; c.stroke(); c.globalAlpha = alpha; }
  });
  // corner brackets around the hand
  const xs = pts.map((p) => p[0]), ys = pts.map((p) => p[1]), pad = 18 * unit;
  const x0 = Math.max(2, Math.min(...xs) - pad), y0 = Math.max(2, Math.min(...ys) - pad), x1 = Math.min(w - 2, Math.max(...xs) + pad), y1 = Math.min(h - 2, Math.max(...ys) + pad);
  const n = Math.min(22, (x1 - x0) / 4, (y1 - y0) / 4);
  c.beginPath();
  for (const [x, y, sx1, sy1] of [[x0, y0, 1, 1], [x1, y0, -1, 1], [x0, y1, 1, -1], [x1, y1, -1, -1]]) { c.moveTo(x + sx1 * n, y); c.lineTo(x, y); c.lineTo(x, y + sy1 * n); }
  c.lineWidth = 2; c.strokeStyle = main; c.stroke();
  // name tag, with a bar that fills while the sign is held
  const text = known ? info.label : "Tracking";
  c.font = "14px Bahnschrift, 'Segoe UI', sans-serif"; c.textBaseline = "middle";
  const tw2 = c.measureText(text).width + 20, lx = clamp(x0, 2, w - tw2 - 2), ly = y0 > 34 ? y0 - 32 : Math.min(h - 30, y1 + 6);
  c.fillStyle = "rgba(6,11,15,.86)"; c.fillRect(lx, ly, tw2, 26);
  c.fillStyle = "#fff"; c.fillText(text, lx + 10, ly + 13);
  c.fillStyle = main; c.fillRect(lx, ly + 24, tw2 * (info.progress || 0), 2);
  c.globalAlpha = 1;
}
function renderCamera(c) {
  setText("vCam", c.running ? (c.hand ? c.label : "Watching") : c.connecting ? "Starting..." : "Off");
  pip("pipCam", c.running ? "on" : "off"); $("kCam").classList.toggle("on", c.running);
  if (!camIsOpen()) return;
  $("camChip").hidden = !c.running;
  setText("camEmpty", c.connecting || camWantStart ? "Starting camera..." : c.running ? "Waiting for picture..." : "Camera is off");
  setText("camSub", c.running ? (c.mode && c.last ? c.mode + " | Did: " + c.last : c.last ? "Did: " + c.last : c.mouse ? "Air mouse on" : c.mode || c.source) : "");
  if (!c.running) setText("camFps", "");
  const sig = JSON.stringify([c.libs, c.model, c.downloading, c.running, c.connecting, c.error, c.cameras, c.probing, c.source, c.air_mouse, c.hold, c.step]);
  $("camDl").style.width = Math.round(c.progress * 100) + "%";
  if (sig === camSig) return; camSig = sig;
  let hint = "";
  if (!c.libs) hint = "Hand tracking needs one add-on. In the JARVIS folder run:  .venv\\Scripts\\pip install mediapipe   and restart.";
  else if (!c.model) hint = "One-time download of a small hand-tracking model (about 8 MB). It runs on this PC.";
  else if (c.running) hint = "Hand control is on. Hold a sign steady for a moment and JARVIS will act on it.";
  else if (c.connecting) hint = "Opening the camera...";
  else hint = "Pick a camera and press Start. Hold each sign for about a second; a hand just passing through does nothing.";
  $("camHint").textContent = hint; note2("camMsg", c.error || "", "err");
  $("camDlBar").hidden = !c.downloading;
  $("camDownload").hidden = !(c.libs && !c.model && !c.downloading);
  $("camStart").hidden = !(c.libs && c.model && !c.running && !c.connecting); $("camStop").hidden = !(c.running || c.connecting);
  const sel = $("camSource"); sel.innerHTML = "";
  const known = c.cameras.map((x) => String(x.index));
  for (const x of c.cameras) { const o = document.createElement("option"); o.value = x.index; o.textContent = x.label; sel.appendChild(o); }
  if (!c.cameras.length) { const o = document.createElement("option"); o.value = "0"; o.textContent = c.probing ? "Looking for cameras..." : "Camera 0 (built-in)"; sel.appendChild(o); }
  const net = document.createElement("option"); net.value = "url"; net.textContent = "Phone / network stream..."; sel.appendChild(net);
  const isUrl = c.source.startsWith("http") || c.source.startsWith("rtsp");
  sel.value = isUrl ? "url" : (known.includes(c.source) || !known.length) ? c.source : "url";
  if (isUrl) $("camUrl").value = c.source;
  $("camUrl").hidden = sel.value !== "url";
  $("optMouse").checked = c.air_mouse; $("optHold").value = c.hold; $("optStep").value = c.step;
  setText("holdVal", Number(c.hold).toFixed(1) + " s"); setText("stepVal", c.step + "%");
  const lg = $("camLegend"); lg.innerHTML = "";
  for (const [a, b] of c.legend) { const d = document.createElement("div"); d.innerHTML = "<b></b><span></span>"; d.children[0].textContent = a; d.children[1].textContent = b; lg.appendChild(d); }
}

/* ---------------------------------------------------------------- voice panel */
function openVoice() { $("voiceModal").classList.add("open"); syncModal(); }
function closeVoice() { $("voiceModal").classList.remove("open"); syncModal(); }
let voiceSig = "";
function renderVoice(v) {
  const state = v.active ? "Locked to you" : v.enrolled ? "Off" : "Not set up";
  setText("vVoice", state); pip("pipVoice", v.active ? "on" : v.enrolled ? "off" : "warn");
  $("kVoice").classList.toggle("on", v.active);
  setText("vcState", state);
  const en = v.enroll;
  $("vcLevel").style.width = Math.round(clamp(en.level * 1.6) * 100) + "%";
  const sig = JSON.stringify([v.libs, v.model, v.enrolled, v.enabled, v.active, v.downloading, v.error, en.active, en.step, en.recording, en.message, en.result, v.threshold, v.tts_voice, v.score != null]);
  $("vcDl").style.width = Math.round(v.progress * 100) + "%";
  if (sig === voiceSig) return; voiceSig = sig;
  let hint = "", msg = en.message || v.error || "";
  if (!v.libs) hint = "Voice lock needs a small add-on. In the JARVIS folder run:  .venv\\Scripts\\pip install sherpa-onnx   and restart.";
  else if (!v.model) hint = "One-time download of a 26 MB voice-recognition model. It runs on this PC; your voice never leaves it.";
  else if (en.active) hint = "Sentence " + Math.min(en.step + 1, en.total) + " of " + en.total + ". Press Record and read it out loud in your normal voice.";
  else if (!v.enrolled) hint = "Teach JARVIS your voice: you'll read five short sentences. Afterwards it ignores every other voice.";
  else hint = v.active ? "JARVIS only obeys your voice. Everyone else is ignored." + (v.score != null ? "  Last match: " + v.score.toFixed(2) + "." : "")
                      : "Your voice is saved but the lock is off, so JARVIS listens to everyone.";
  if (en.result) msg = "Saved. Match bar " + en.result.threshold + ", consistency " + en.result.consistency + ". " + en.message;
  $("vcHint").textContent = hint; note2("vcMsg", msg, v.error ? "err" : en.result ? "ok" : "");
  $("vcDlBar").hidden = !v.downloading; $("vcEnroll").hidden = !en.active;
  const show = (id, on) => { $(id).hidden = !on; };
  show("vcDownload", v.libs && !v.model && !v.downloading); show("vcStart", v.libs && v.model && !en.active);
  $("vcStart").textContent = v.enrolled ? "Teach it again" : "Start setup";
  show("vcRecord", en.active); $("vcRecord").disabled = en.recording; $("vcRecord").textContent = en.recording ? "Listening..." : "Record";
  show("vcCancel", en.active); show("vcClear", v.enrolled && !en.active);
  const lock = $("vcLock"); lock.hidden = !v.enrolled || en.active; lock.textContent = v.active ? "Turn lock off" : "Turn lock on"; lock.className = "pill " + (v.active ? "" : "go");
  const dots = $("vcDots"); dots.innerHTML = "";
  for (let i = 0; i < en.total; i++) { const d = document.createElement("i"); d.className = i < en.step ? "done" : i === en.step && en.active ? "now" : ""; dots.appendChild(d); }
  setText("vcPrompt", en.prompt || "");
  const list = $("ttsList"); list.innerHTML = "";
  for (const o of v.voices) { const b = document.createElement("button"); b.className = "pill" + (o.id === v.tts_voice ? " cur" : ""); b.textContent = o.name;
    b.onclick = () => api("/api/tts", { voice: o.id }).then(() => api("/api/tts_test", {})); list.appendChild(b); }
}
function note2(id, text, cls) { const n = $(id); n.textContent = text; n.className = "note " + (cls || ""); }


/* Plasma dust orb (WebGL2). JarvisOrb.draw() returns false when WebGL2 is unavailable. */
window.JarvisOrb = (function () {
  const N = 170000;
  const NOISE = `
  vec3 m289(vec3 x){return x-floor(x/289.)*289.;} vec4 m289(vec4 x){return x-floor(x/289.)*289.;}
  vec4 perm(vec4 x){return m289((x*34.+1.)*x);}
  float snoise(vec3 v){
    const vec2 C=vec2(1./6.,1./3.); vec3 i=floor(v+dot(v,C.yyy)), x0=v-i+dot(i,C.xxx);
    vec3 g=step(x0.yzx,x0.xyz), l=1.-g, i1=min(g.xyz,l.zxy), i2=max(g.xyz,l.zxy);
    vec3 x1=x0-i1+C.x, x2=x0-i2+C.y, x3=x0-.5; i=m289(i);
    vec4 p=perm(perm(perm(i.z+vec4(0.,i1.z,i2.z,1.))+i.y+vec4(0.,i1.y,i2.y,1.))+i.x+vec4(0.,i1.x,i2.x,1.));
    vec4 j=p-49.*floor(p/49.), x_=floor(j/7.), y_=floor(j-7.*x_);
    vec4 x=(x_*2.+.5)/7.-1., y=(y_*2.+.5)/7.-1., h=1.-abs(x)-abs(y);
    vec4 b0=vec4(x.xy,y.xy), b1=vec4(x.zw,y.zw), s0=floor(b0)*2.+1., s1=floor(b1)*2.+1., sh=-step(h,vec4(0.));
    vec4 a0=b0.xzyw+s0.xzyw*sh.xxyy, a1=b1.xzyw+s1.xzyw*sh.zzww;
    vec3 p0=vec3(a0.xy,h.x), p1=vec3(a0.zw,h.y), p2=vec3(a1.xy,h.z), p3=vec3(a1.zw,h.w);
    vec4 n=1.79284291400159-.85373472095314*vec4(dot(p0,p0),dot(p1,p1),dot(p2,p2),dot(p3,p3));
    p0*=n.x;p1*=n.y;p2*=n.z;p3*=n.w;
    vec4 m=max(.6-vec4(dot(x0,x0),dot(x1,x1),dot(x2,x2),dot(x3,x3)),0.); m*=m;
    return 42.*dot(m*m,vec4(dot(p0,x0),dot(p1,x1),dot(p2,x2),dot(p3,x3)));
  }`;
  const VS = `#version 300 es
  precision highp float;
  uniform float t, lv, boot, px, R; uniform vec2 res, center;
  uniform vec3 cDeep, cMid, cHot;
  out vec3 col;
  ${NOISE}
  float hu(uint n, uint k){ uint x=n*747796405u+k*2891336453u; x=((x>>((x>>28u)+4u))^x)*277803737u; return float((x>>22u)^x)/4294967295.; }
  uniform float bands[16]; uniform float rip;
  void main(){
    uint n=uint(gl_VertexID); float i=float(gl_VertexID), u=hu(n,1u);
    float y=1.-2.*(i+.5)/${N}., s=sqrt(1.-y*y), a=float(n*2654435769u)*(6.28318531/4294967296.);
    vec3 d=vec3(cos(a)*s, y, sin(a)*s);
    float inner = step(.82,u);                                  // some grains fill the inside
    float shell = mix(1.+(hu(n,2u)-.5)*.07, .35+.6*hu(n,3u), inner);
    vec3 flow=d*.95+vec3(0.,0.,t*.16);
    float big=snoise(flow), mid=snoise(d*2.1-vec3(t*.22));
    float ang=atan(d.y,d.x)-t*.18;
    float curl=fract(ang/6.28318+length(d.xy)*.35);               // nautilus-like curl
    float r=shell*(.86+.26*smoothstep(0.,.85,curl)*(1.-smoothstep(.9,1.,curl))+.24*big+.10*mid);
    r*=1.+pow(hu(n,6u),6.)*.24;                                  // loose outer dust, the same on every side
    float bf=(atan(d.x,d.z)/6.28318+.5)*16.; int b0=int(bf)%16;
    float band=mix(bands[b0],bands[(b0+1)%16],fract(bf));
    r*=1.+band*.22*(.5+.5*snoise(d*3.2+t*2.))+lv*(.14+.10*rip*sin(length(d.xy)*9.-t*9.+d.y*3.));
    vec3 p=d*r;
    float tw=1.3*snoise(d*.7+vec3(t*.09))+(1.-length(p.xy))*1.6; // swirl that folds the cloud into a curl
    float c=cos(tw), sn=sin(tw); p.xy=mat2(c,sn,-sn,c)*p.xy;
    float ry=t*.12; p.xz=mat2(cos(ry),sin(ry),-sin(ry),cos(ry))*p.xz;
    p+=.012*vec3(snoise(d*9.+t*.6), snoise(d*9.+17.), snoise(d*9.+31.));
    float fold=pow(1.-abs(snoise(d*1.35+vec3(t*.12,0.,0.))),5.); // bright curling ridge
    float vein=pow(1.-abs(snoise(d*4.6+vec3(0.,t*.25,0.))),7.);  // thin filaments
    float rim=pow(1.-abs(normalize(p+1e-4).z),2.5);
    float body=smoothstep(.15,.9,snoise(d*.9+vec3(t*.1)))*.5+smoothstep(.45,.85,curl)*.4;
    float heat=clamp(body+fold*.7+vein*.45+rim*.35+lv*.25,0.,1.3);
    vec3 c3=mix(cDeep,cMid,smoothstep(.08,.6,heat)); c3=mix(c3,cHot,smoothstep(.6,1.15,heat));
    col=c3*(.13+.24*heat+.09*rim)*(.6+.8*hu(n,4u))*boot;
    float persp=1./(1.-p.z*.18);
    vec2 pos=center+p.xy*R*persp*vec2(1.,-1.);
    gl_Position=vec4(pos/res*2.-1.,0.,1.); gl_Position.y*=-1.;
    gl_PointSize=(1.+.9*hu(n,5u))*px*persp;
    col*=clamp(pow(R/(150.*px),1.3),.8,2.2)*.85;
  }`;
  const FS = `#version 300 es
  precision highp float; in vec3 col; out vec4 o;
  void main(){ float d=length(gl_PointCoord-.5)*2.; vec3 c=col*smoothstep(1.,.2,d); o=vec4(c,max(c.r,max(c.g,c.b))); }`;
  const HVS = `#version 300 es
  void main(){ vec2 p=vec2((gl_VertexID<<1)&2, gl_VertexID&2); gl_Position=vec4(p*2.-1.,0.,1.); }`;
  const HFS = `#version 300 es
  precision highp float; uniform vec2 res, center; uniform float R, k; uniform vec3 cDeep; out vec4 o;
  void main(){ vec2 q=vec2(gl_FragCoord.x, res.y-gl_FragCoord.y); float d=length(q-center)/R;
    vec3 c=cDeep*(.50*exp(-d*d*1.1)+.12*exp(-d*.9))*k*smoothstep(3.2,1.6,d); o=vec4(c,max(c.r,max(c.g,c.b))); }`;

  // geometric lattice inside the dust: two counter-turning polyhedra with light running along the edges
  const LVS = `#version 300 es
  precision highp float; layout(location=0) in vec3 a; layout(location=1) in vec3 m;   // m: along edge, edge id, layer
  uniform float t, lv, R; uniform vec2 res, center; out float s; out float id;
  void main(){
    float dir=m.z<.5?1.:-1.4, ay=t*.35*dir, ax=.45+t*.17*dir;
    vec3 p=a*(m.z<.5?.74:.45)*(1.+lv*.22+.03*sin(t*1.3+m.z*3.));
    float c=cos(ay), n=sin(ay); p.xz=mat2(c,n,-n,c)*p.xz; c=cos(ax); n=sin(ax); p.yz=mat2(c,n,-n,c)*p.yz;
    vec2 pos=center+p.xy*R/(1.-p.z*.18)*vec2(1.,-1.);
    gl_Position=vec4(pos.x/res.x*2.-1., 1.-pos.y/res.y*2., 0., 1.); s=m.x; id=m.y;
  }`;
  const LFS = `#version 300 es
  precision highp float; in float s; in float id; uniform float t, lv, boot; uniform vec3 cMid, cHot; out vec4 o;
  void main(){
    float h=fract(sin(id*91.7)*4375.5), run=exp(-pow((fract(s-t*(.35+.4*h)+h)-.5)*9.,2.));
    vec3 c=(cMid*.30+cHot*run*(.85+lv))*boot; o=vec4(c,max(c.r,max(c.g,c.b)));
  }`;
  function solid(verts, layer, out, first) {           // edges = the closest vertex pairs
    const d = (p, q) => Math.hypot(p[0] - q[0], p[1] - q[1], p[2] - q[2]);
    const v = verts.map((p) => { const l = Math.hypot(...p); return p.map((x) => x / l); });
    let min = 9; v.forEach((p, i) => v.forEach((q, j) => { if (i < j) min = Math.min(min, d(p, q)); }));
    let id = first;
    v.forEach((p, i) => v.forEach((q, j) => { if (i < j && d(p, q) < min * 1.05) { out.push(...p, 0, id, layer, ...q, 1, id, layer); id++; } }));
  }
  let lines, vao, lineCount = 0;
  function lattice() {
    const f = 1.618034, ico = [], out = [];
    for (const a of [-1, 1]) for (const b of [-f, f]) ico.push([0, a, b], [a, b, 0], [b, 0, a]);
    solid(ico, 0, out, 0);
    solid([[1,0,0],[-1,0,0],[0,1,0],[0,-1,0],[0,0,1],[0,0,-1]], 1, out, 40);
    lines = program(LVS, LFS); vao = gl.createVertexArray(); gl.bindVertexArray(vao);
    gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer()); gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(out), gl.STATIC_DRAW);
    for (const [loc, off] of [[0, 0], [1, 12]]) { gl.enableVertexAttribArray(loc); gl.vertexAttribPointer(loc, 3, gl.FLOAT, false, 24, off); }
    gl.bindVertexArray(null); lineCount = out.length / 6;
  }

  const PAL = {                       // deep, mid, hot
    idle: [[.85,.04,.02],[1,.30,.04],[1,.82,.45]],
    listening: [[.90,.08,.02],[1,.45,.06],[1,.88,.55]],
    thinking: [[.03,.14,.85],[.12,.50,1],[.80,.94,1]],
    error: [[.55,0,.02],[.85,.05,.05],[1,.45,.35]],
  };
  PAL.speaking = PAL.listening;
  let tk = 0, calm = 0, soft = 0; let peak = .25; const bnd = new Float32Array(16);
  let gl, cv, dust, halo, t = 0, lvl = 0, boot = 0, dead = false;
  const cur = PAL.idle.map((c) => c.slice());
  const speed = { idle: .7, listening: 1.1, thinking: .4, speaking: .4, error: .4 };
  let spd = .7;

  function program(vs, fs) {
    const p = gl.createProgram();
    for (const [type, src] of [[gl.VERTEX_SHADER, vs], [gl.FRAGMENT_SHADER, fs]]) {
      const s = gl.createShader(type); gl.shaderSource(s, src); gl.compileShader(s);
      if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(s));
      gl.attachShader(p, s);
    }
    gl.linkProgram(p);
    if (!gl.getProgramParameter(p, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(p));
    const u = {}; return { p, u: (n) => (n in u ? u[n] : (u[n] = gl.getUniformLocation(p, n))) };
  }
  function setup() { dust = program(VS, FS); halo = program(HVS, HFS); lattice(); }
  function init(under) {
    cv = document.createElement("canvas");
    cv.style.cssText = "position:absolute;inset:0;width:100%;height:100%;pointer-events:none";
    gl = cv.getContext("webgl2", { antialias: false, premultipliedAlpha: true });
    if (!gl) { dead = true; return; }
    try { setup(); } catch (e) { console.error("orb:", e); dead = true; return; }
    cv.addEventListener("webglcontextlost", (e) => e.preventDefault());
    cv.addEventListener("webglcontextrestored", setup);
    under.after(cv);
  }
  function draw(under, dt, state, level, spectrum) {
    if (!gl && !dead) init(under);
    if (dead) return false;
    const W = under.clientWidth, H = under.clientHeight, dpr = Math.min(window.devicePixelRatio || 1, 2);
    const w = Math.round(W * dpr), h = Math.round(H * dpr);
    if (cv.width !== w || cv.height !== h) { cv.width = w; cv.height = h; }
    const k = 1 - Math.exp(-dt * 4);
    // auto gain: a quiet mic moves the orb as much as a loud one
    peak = Math.max(level, peak * Math.exp(-dt * .25), .25);
    const loud = state !== "thinking" && level > .03 ? Math.min(1, level / peak) : 0;
    lvl += (loud - lvl) * (1 - Math.exp(-dt * (loud > lvl ? 22 : 7)));
    for (let i = 0; i < 16; i++) bnd[i] = state === "listening" || state === "speaking"
      ? Math.min(1, ((spectrum[i * 3] || 0) + (spectrum[i * 3 + 1] || 0) + (spectrum[i * 3 + 2] || 0)) / 3 * 1.4) : bnd[i] * Math.exp(-dt * 6);
    spd += ((speed[state] || .7) - spd) * k; // while JARVIS talks: a slow, gentle breath. tk eases between the two styles so there is no jump
    tk += ((state === "speaking" ? 1 : 0) - tk) * k;
    calm += (lvl - calm) * (1 - Math.exp(-dt * 2.5));
    soft += (calm - soft) * (1 - Math.exp(-dt * 4));          // second pass rounds off the steps between updates
    const lv = lvl * (1 - tk) + soft * .28 * tk;
    t += dt * (spd + lvl * 1.2 * (1 - tk)); boot = Math.min(1, boot + dt / 1.7);
    const goal = PAL[state] || PAL.idle;
    cur.forEach((c, i) => c.forEach((v, j) => { c[j] = v + (goal[i][j] - v) * k; }));
    const R = Math.max(10, Math.min(w * .21, (h - 120 * dpr) / 2.6)) * (1 + .08 * lv) * (.6 + .4 * boot);
    gl.viewport(0, 0, w, h); gl.clearColor(0, 0, 0, 0); gl.clear(gl.COLOR_BUFFER_BIT);
    gl.enable(gl.BLEND); gl.blendFunc(gl.ONE, gl.ONE);
    gl.useProgram(halo.p);
    gl.uniform2f(halo.u("res"), w, h); gl.uniform2f(halo.u("center"), w / 2, h * .485);
    gl.uniform1f(halo.u("R"), R); gl.uniform1f(halo.u("k"), boot * (1 + .7 * lv)); gl.uniform3fv(halo.u("cDeep"), cur[0]);
    gl.drawArrays(gl.TRIANGLES, 0, 3);
    gl.useProgram(dust.p);
    gl.uniform2f(dust.u("res"), w, h); gl.uniform2f(dust.u("center"), w / 2, h * .485);
    gl.uniform1fv(dust.u("bands[0]"), bnd.map((v) => v * (1 - tk))); gl.uniform1f(dust.u("rip"), 1 - tk); gl.uniform1f(dust.u("t"), t); gl.uniform1f(dust.u("lv"), lv); gl.uniform1f(dust.u("boot"), boot);
    gl.uniform1f(dust.u("R"), R); gl.uniform1f(dust.u("px"), Math.max(1, Math.min(1.35, R / 300)));
    gl.uniform3fv(dust.u("cDeep"), cur[0]); gl.uniform3fv(dust.u("cMid"), cur[1]); gl.uniform3fv(dust.u("cHot"), cur[2]);
    gl.drawArrays(gl.POINTS, 0, N);
    gl.useProgram(lines.p); gl.bindVertexArray(vao);
    gl.uniform2f(lines.u("res"), w, h); gl.uniform2f(lines.u("center"), w / 2, h * .485);
    gl.uniform1f(lines.u("t"), t); gl.uniform1f(lines.u("lv"), lv); gl.uniform1f(lines.u("boot"), boot); gl.uniform1f(lines.u("R"), R);
    gl.uniform3fv(lines.u("cMid"), cur[1]); gl.uniform3fv(lines.u("cHot"), cur[2]);
    gl.drawArrays(gl.LINES, 0, lineCount); gl.bindVertexArray(null);
    return true;
  }
  return { draw };
})();

/* ---------------------------------------------------------------- the neural orb (matches the reference video) */
const OR = { pts: [], rot: 0, boot: 0, col: [255, 92, 40], lv: 0, prev: 0 };
(function buildOrb() {
  const r = rng(7), N = 1500;
  for (let i = 0; i < N; i++) {
    const v = r() * 2 - 1, th = r() * TAU, s = Math.sqrt(1 - v * v);
    OR.pts.push({ ux: s * Math.cos(th), uy: v, uz: s * Math.sin(th), ph: r() * TAU, sz: .45 + r() * 1.1, hot: r() < .18 });
  }
})();
const ORB_DOT = sprite("255,120,60", 48), ORB_HOT = sprite("255,214,150", 48), ORB_GLOW = sprite("255,80,30", 128);
const ORB_BLUE = sprite("90,150,255", 48), ORB_BLUE_GLOW = sprite("50,110,255", 128);

function frameOrb(now, dt) {
  const state = S ? S.state : "idle", level = S ? S.level : 0, spec = S && S.spectrum.length ? S.spectrum : null;
  OR.lv = lerp(OR.lv, level, ease(dt, level > OR.lv ? 16 : 5));
  for (let b = 0; b < 32; b++) {                                  // voice bands, smoothed so the shape flows
    const t = spec ? (spec[Math.min(spec.length - 1, Math.floor(b * spec.length / 32))] || 0)
      : state === "idle" ? 0 : level * (.35 + .65 * Math.abs(Math.sin(now / 230 + b * .6)));
    bandS[b] = lerp(bandS[b], clamp(t * 1.25), ease(dt, t > bandS[b] ? 20 : 6));
  }
  if (window.JarvisOrb && JarvisOrb.draw(cv, dt, state, level, bandS)) { cx2.clearRect(0, 0, cv.width, cv.height); return; }
  // no WebGL2: the simple particle orb below, with a note saying so
  const thinking = state === "thinking";
  const goalSpin = { idle: .12, listening: .2, thinking: .1, speaking: .12, error: .05 }[state] || .12;
  G.spin = lerp(G.spin || .12, goalSpin, ease(dt, 2)); G.rot = (G.rot || 0) + dt * G.spin;
  OR.boot = clamp(OR.boot + dt / 1.7);
  const bootE = 1 - Math.pow(1 - OR.boot, 3);
  const goal = thinking ? [70, 150, 255] : state === "error" ? [220, 40, 40]
    : (state === "listening" || state === "speaking") ? [255, 140, 60] : [255, 92, 40];
  for (let i = 0; i < 3; i++) OR.col[i] = lerp(OR.col[i], goal[i], ease(dt, 3));
  const dot = thinking ? ORB_BLUE : ORB_DOT, hot = thinking ? ORB_BLUE : ORB_HOT, glow = thinking ? ORB_BLUE_GLOW : ORB_GLOW;

  const ctx = cx2; ctx.setTransform(DPR, 0, 0, DPR, 0, 0); ctx.clearRect(0, 0, W, H);
  const R = Math.min(W * .21, (H - 120) / 2.5) * (1 + .05 * OR.lv) * (.55 + .45 * bootE);
  mouse.x = lerp(mouse.x, mouse.tx, ease(dt, 3)); mouse.y = lerp(mouse.y, mouse.ty, ease(dt, 3));
  const cx = W / 2 + mouse.x * 12, cy = H * .485 + mouse.y * 8;
  const t = now / 1000, cr = Math.cos(G.rot), sr = Math.sin(G.rot);

  ctx.globalCompositeOperation = "lighter";
  // soft bloom behind the orb, the way the video's orb glows into the dark
  ctx.globalAlpha = (.7 + .3 * OR.lv) * bootE;
  ctx.drawImage(glow, cx - R * 1.9, cy - R * 1.9, R * 3.8, R * 3.8);
  ctx.globalAlpha = 1;

  // the particles: a lumpy blob that bulges where your voice is loud
  for (let i = 0; i < OR.pts.length; i++) {
    const p = OR.pts[i], ux = p.ux, uy = p.uy, uz = p.uz;
    const lon = Math.floor(((Math.atan2(uz, ux) + Math.PI) / TAU) * 32) % 32;
    const lumps = .09 * Math.sin(3.1 * ux + t * .9 + p.ph) + .07 * Math.sin(4.3 * uy - t * .7 + p.ph * .5)
      + .05 * Math.cos(5.2 * uz + t * 1.1) + .02 * Math.sin(p.ph + t * 2.2);
    const voice = bandS[lon] * .32 * (.35 + .65 * (uy + 1) / 2);
    const rad = (1 + lumps + voice) * R;
    const x = ux * rad, y = uy * rad, z = uz * rad;
    const x1 = x * cr - z * sr, z1 = x * sr + z * cr;
    const depth = (z1 / R + 1) / 2;                                  // 0 = back, 1 = front
    const s = p.sz * (3.4 + 3 * depth) * (.85 + .5 * OR.lv);
    ctx.globalAlpha = (.3 + .7 * depth) * bootE;
    const img = p.hot && depth > .55 ? hot : dot;
    ctx.drawImage(img, cx + x1 - s, cy + y - s, s * 2, s * 2);
  }
  ctx.globalAlpha = 1; ctx.globalCompositeOperation = "source-over";
  ctx.fillStyle = "#888"; ctx.font = "12px sans-serif"; ctx.fillText("Basic orb: WebGL2 is not available", 12, H - 12);
}

/* ---------------------------------------------------------------- the particle globe */
const cv = $("globe"), cx2 = cv.getContext("2d");
let W = 0, H = 0, DPR = 1, dprLevel = 1.5;     // dprLevel must exist before fit() first runs
function fit() {
  DPR = Math.min(window.devicePixelRatio || 1, typeof dprLevel === "number" ? dprLevel : 1.5);
  W = cv.clientWidth; H = cv.clientHeight; cv.width = Math.round(W * DPR); cv.height = Math.round(H * DPR);
}
new ResizeObserver(fit).observe(cv); fit();

function rng(seed) { let s = seed; return () => (s = (s * 16807) % 2147483647) / 2147483647; }
function sprite(rgb, size = 64) {
  const c = document.createElement("canvas"); c.width = c.height = size; const g = c.getContext("2d");
  const grd = g.createRadialGradient(size / 2, size / 2, 0, size / 2, size / 2, size / 2);
  grd.addColorStop(0, `rgba(${rgb},1)`); grd.addColorStop(.18, `rgba(${rgb},.85)`); grd.addColorStop(.5, `rgba(${rgb},.18)`); grd.addColorStop(1, `rgba(${rgb},0)`);
  g.fillStyle = grd; g.fillRect(0, 0, size, size); return c;
}
const SP = { orange: sprite("255,164,70"), gold: sprite("255,226,150"), white: sprite("235,245,250"), cyan: sprite("105,191,218") };
const G = { pts: [], edges: [], shell: [], sparks: [], rot: 0, tilt: .42, spin: .1, boot: 0, fps: 60, stride: 1, lvl: 0, cost: 4 };
(function build() {
  const r = rng(11), N = 860;
  for (let i = 0; i < N; i++) {
    const v = r() * 2 - 1, th = r() * TAU, rad = r() < .62 ? .86 + .14 * r() : .3 + .56 * Math.pow(r(), .7), s = Math.sqrt(1 - v * v);
    G.pts.push({ x: s * Math.cos(th) * rad, y: v * rad, z: s * Math.sin(th) * rad, sz: .55 + r() * 1.25, ph: r() * TAU, gold: r() < .14, rad,
      band: Math.floor(((th + Math.PI * 2) % TAU) / TAU * 32) % 32 });
  }
  for (let i = 0; i < N && G.edges.length < 720; i++) {
    if (r() > .75) continue; const a = G.pts[i], near = [];
    for (let j = 0; j < N; j++) if (j !== i) { const b = G.pts[j], d = (a.x - b.x) ** 2 + (a.y - b.y) ** 2 + (a.z - b.z) ** 2; if (d < .05) near.push([d, j]); }
    near.sort((p, q) => p[0] - q[0]); for (const [, j] of near.slice(0, 2)) G.edges.push([i, j]);
  }
  for (let i = 0; i < 320; i++) {
    const v = r() * 2 - 1, th = r() * TAU, rad = 1.3 + r() * .5, s = Math.sqrt(1 - v * v);
    G.shell.push({ x: s * Math.cos(th) * rad, y: v * rad, z: s * Math.sin(th) * rad, sz: .4 + r() * .8 });
  }
  for (let i = 0; i < 18; i++) G.sparks.push({ e: Math.floor(r() * G.edges.length), t: r(), v: .25 + r() * .5 });
})();
const RINGS = [{ rx: 1.55, ry: .5, rot: .3, sp: .05, n: 2 }, { rx: 1.95, ry: .78, rot: -.55, sp: -.035, n: 3 }, { rx: 2.4, ry: .98, rot: 1.15, sp: .025, n: 2 }];
const V = { lv: 0, ring: 0, arcs: 0, rip: 0, err: 0, prev: 0 };
const bandS = new Float32Array(32);
const mouse = { x: 0, y: 0, tx: 0, ty: 0 };
addEventListener("mousemove", (e) => { mouse.tx = e.clientX / innerWidth * 2 - 1; mouse.ty = e.clientY / innerHeight * 2 - 1; });
let pings = [], lastPing = 0, pulses = [], lastPulse = 0;
const flow = Array.from({ length: 46 }, () => ({ a: Math.random() * TAU, r: 1.1 + Math.random() * .9, v: .18 + Math.random() * .3 }));                 // smoothed voice energy per band (drives the globe's shape)
const sx = new Float32Array(G.pts.length), sy = new Float32Array(G.pts.length), sz = new Float32Array(G.pts.length);
let ripples = [], lastRipple = 0;

function frameGlobe(now, dt) {
  const state = S ? S.state : "idle", level = S ? S.level : 0, spec = S && S.spectrum.length ? S.spectrum : null;
  V.lv = lerp(V.lv, level, ease(dt, level > V.lv ? 16 : 5));
  V.ring = lerp(V.ring, state === "listening" || state === "speaking" ? 1 : 0, ease(dt, 4));
  V.arcs = lerp(V.arcs, state === "thinking" ? 1 : 0, ease(dt, 3));
  V.err = lerp(V.err, state === "error" ? 1 : 0, ease(dt, 5));
  // voice bands: smooth attack/release so the shape flows instead of flickering
  for (let b = 0; b < 32; b++) {
    const t = spec ? (spec[Math.min(spec.length - 1, Math.floor(b * spec.length / 32))] || 0)
      : state === "idle" ? 0 : level * (.35 + .65 * Math.abs(Math.sin(now / 230 + b * .6)));
    bandS[b] = lerp(bandS[b], clamp(t * 1.25), ease(dt, t > bandS[b] ? 20 : 6));
  }
  if (V.lv - V.prev > .1 && now - lastRipple > 240) { ripples.push(now); lastRipple = now; }   // a ripple on every burst of voice
  V.prev = lerp(V.prev, V.lv, ease(dt, 10));
  const goalSpin = { idle: .1, listening: .16, thinking: .1, speaking: .12, error: .05 }[state] || .1;
  G.spin = lerp(G.spin, goalSpin, ease(dt, 2)); G.rot += dt * G.spin; G.boot = clamp(G.boot + dt / 1.7);
  for (let i = 0; i < 3; i++) acc.cur[i] = lerp(acc.cur[i], acc.goal[i], ease(dt, 4));
  document.documentElement.style.setProperty("--accent", `rgb(${acc.cur.map(Math.round)})`);

  const ctx = cx2; ctx.setTransform(DPR, 0, 0, DPR, 0, 0); ctx.clearRect(0, 0, W, H);
  const bootE = 1 - Math.pow(1 - G.boot, 3);
  const R = Math.min(W * .215, (H - 120) / 2.45) * (1 + .06 * V.lv + .012 * Math.sin(now / 1500)) * (.55 + .45 * bootE);
  mouse.x = lerp(mouse.x, mouse.tx, ease(dt, 3)); mouse.y = lerp(mouse.y, mouse.ty, ease(dt, 3));
  const cx = W / 2 + mouse.x * 14, cy = H * .485 + mouse.y * 10;                 // centred on the stage, drifting a touch toward the cursor
  const cyc = Math.cos(G.rot), syc = Math.sin(G.rot), cp = Math.cos(G.tilt), sp = Math.sin(G.tilt);
  const lv = V.lv;

  ctx.globalCompositeOperation = "source-over";

  // orbit rings: fine dotted ellipses with a few travelling markers
  ctx.globalCompositeOperation = "source-over";
  const nodes = [];
  for (const ring of RINGS) {
    ctx.save(); ctx.translate(cx, cy); ctx.rotate(ring.rot + Math.sin(now / 9000 + ring.rx) * .04);
    ctx.setLineDash([1, 7]); ctx.lineCap = "round"; ctx.lineWidth = 1.4; ctx.strokeStyle = "rgba(150,178,188,.42)";
    ctx.beginPath(); ctx.ellipse(0, 0, ring.rx * R * bootE, ring.ry * R * bootE, 0, 0, TAU); ctx.stroke(); ctx.setLineDash([]);
    for (let k = 0; k < ring.n; k++) {
      const a = now / 1000 * ring.sp * TAU + k * TAU / ring.n, x = Math.cos(a) * ring.rx * R * bootE, y = Math.sin(a) * ring.ry * R * bootE;
      if (G.lvl < 2) {                                                   // a fading comet tail behind each marker
        const dir = ring.sp >= 0 ? 1 : -1;
        for (let j = 1; j <= 9; j++) {
          const a2 = a - dir * j * .055, tx = Math.cos(a2) * ring.rx * R * bootE, ty = Math.sin(a2) * ring.ry * R * bootE;
          ctx.fillStyle = `rgba(255,216,140,${.5 * (1 - j / 10)})`; ctx.fillRect(tx - 1.2, ty - 1.2, 2.4, 2.4);
        }
      }
      ctx.fillStyle = "rgba(255,216,140,.95)"; ctx.fillRect(x - 2.2, y - 2.2, 4.4, 4.4);
      ctx.strokeStyle = "rgba(255,216,140,.35)"; ctx.strokeRect(x - 5, y - 5, 10, 10);
      const c = Math.cos(ring.rot), s2 = Math.sin(ring.rot); nodes.push([cx + x * c - y * s2, cy + x * s2 + y * c]);
    }
    ctx.restore();
  }

  // outer shell of faint blue dots (turns the other way)
  const cs = Math.cos(-G.rot * .6), ss = Math.sin(-G.rot * .6);
  ctx.globalCompositeOperation = "lighter";
  for (let i = 0; G.lvl < 2 && i < G.shell.length; i += G.stride) {
    const p = G.shell[i], x1 = p.x * cs - p.z * ss, z1 = p.x * ss + p.z * cs, y2 = p.y * cp - z1 * sp, z2 = p.y * sp + z1 * cp, k = 1 / (1.9 - z2 * .5) * 1.9;
    ctx.globalAlpha = (.12 + .3 * (z2 + 1.7) / 3.4) * bootE; const s = p.sz * 4 * k;
    ctx.drawImage(SP.cyan, cx + x1 * R * k - s, cy + y2 * R * k - s, s * 2, s * 2);
  }

  // the dark body of the sphere, so the points read as light on glass
  ctx.globalCompositeOperation = "source-over";
  let g = ctx.createRadialGradient(cx - R * .25, cy - R * .25, R * .1, cx, cy, R * 1.02);
  g.addColorStop(0, `rgba(8,14,18,${.88 * bootE})`); g.addColorStop(.8, `rgba(6,11,15,${.78 * bootE})`); g.addColorStop(1, `rgba(10,16,20,${.2 * bootE})`);
  ctx.fillStyle = g; ctx.beginPath(); ctx.arc(cx, cy, R * 1.02, 0, TAU); ctx.fill();
  ctx.strokeStyle = `rgba(105,191,218,${.16 * bootE})`; ctx.lineWidth = 1; ctx.beginPath(); ctx.arc(cx, cy, R * 1.02, 0, TAU); ctx.stroke();
  ctx.globalCompositeOperation = "lighter";

  // project the globe points once
  const jit = .012 * lv;
  for (let i = 0; i < G.pts.length; i++) {
    const p = G.pts[i], wob = jit * Math.sin(now / 260 + p.ph) + bandS[p.band] * .17 * (.3 + .7 * p.rad);   // the globe swells where your voice is strong
    const px = p.x * (1 + wob), py = p.y * (1 + wob), pz = p.z * (1 + wob);
    const x1 = px * cyc - pz * syc, z1 = px * syc + pz * cyc, y2 = py * cp - z1 * sp, z2 = py * sp + z1 * cp, k = 1 / (1.9 - z2 * .5) * 1.9;
    sx[i] = cx + x1 * R * k; sy[i] = cy + y2 * R * k; sz[i] = z2;
  }
  // network lines in three depth bands
  ctx.lineWidth = 1; ctx.globalAlpha = 1;
  const base = (.2 + .26 * lv) * bootE;
  for (let band = 0; band < 3 && G.lvl < 3; band++) {
    ctx.beginPath();
    for (let ei = 0; ei < G.edges.length; ei += (G.lvl >= 2 ? 2 : 1)) {
      const [a, b] = G.edges[ei];
      const z = (sz[a] + sz[b]) / 2, bi = z > .25 ? 2 : z > -.25 ? 1 : 0; if (bi !== band) continue;
      ctx.moveTo(sx[a], sy[a]); ctx.lineTo(sx[b], sy[b]);
    }
    ctx.strokeStyle = `rgba(${band === 2 ? "238,246,250" : band === 1 ? "170,205,215" : "110,150,165"},${base * (.55 + band * .45)})`; ctx.stroke();
  }
  // glowing points: far side first, then near side
  for (let pass = 0; pass < 2; pass++) {
    for (let i = 0; i < G.pts.length; i += G.stride) {
      const p = G.pts[i], z = sz[i]; if ((z >= 0) !== (pass === 1)) continue;
      const depth = (z + 1) / 2, s = p.sz * (.9 + 1.5 * depth) * (1 + .4 * lv * Math.sin(now / 150 + p.ph));
      ctx.globalAlpha = (pass ? .42 + .5 * depth : .12 + .22 * depth) * bootE;
      ctx.drawImage(p.gold ? SP.gold : SP.orange, sx[i] - s * 1.7, sy[i] - s * 1.7, s * 3.4, s * 3.4);
    }
  }
  ctx.globalAlpha = 1;
  // data sparks racing along the network
  const speedUp = state === "thinking" ? .4 : 1 + 2 * lv;
  for (const sp2 of (G.lvl < 2 ? G.sparks : [])) {
    sp2.t += dt * sp2.v * speedUp; if (sp2.t > 1) { sp2.t = 0; sp2.e = Math.floor(Math.random() * G.edges.length); }
    const [a, b] = G.edges[sp2.e], x = lerp(sx[a], sx[b], sp2.t), y = lerp(sy[a], sy[b], sp2.t), d = (sz[a] + 1) / 2;
    ctx.globalAlpha = .35 + .65 * d; ctx.drawImage(SP.white, x - 7, y - 7, 14, 14);
  }
  ctx.globalAlpha = 1;
  // warm rim light hugging the lower-right edge, as in the reference
  ctx.save(); ctx.beginPath(); ctx.arc(cx, cy, R * 1.02, 0, TAU); ctx.clip();
  g = ctx.createRadialGradient(cx - R * .34, cy - R * .3, R * .7, cx - R * .34, cy - R * .3, R * 1.5);
  g.addColorStop(0, "rgba(255,150,60,0)"); g.addColorStop(.74, "rgba(255,150,60,0)"); g.addColorStop(.93, `rgba(255,165,75,${.28 + .22 * lv})`); g.addColorStop(1, `rgba(255,200,120,${.55 + .25 * lv})`);
  ctx.fillStyle = g; ctx.fillRect(cx - R * 1.2, cy - R * 1.2, R * 2.4, R * 2.4); ctx.restore();
  g = ctx.createRadialGradient(cx, cy, 0, cx, cy, R * .7);
  g.addColorStop(0, `rgba(255,170,90,${.04 + .1 * lv})`); g.addColorStop(1, "rgba(255,170,90,0)"); ctx.fillStyle = g; ctx.fillRect(cx - R, cy - R, R * 2, R * 2);
  ctx.globalCompositeOperation = "source-over";

  // listening / speaking: a ring of bars that moves with the voice
  if (V.ring > .01) {
    const n = 72, rin = R * 1.13;
    ctx.save(); ctx.translate(cx, cy); ctx.lineCap = "round"; ctx.lineWidth = 2.4;
    for (let i = 0; i < n; i++) {
      const f = Math.abs(i / n * 2 - 1), val = bandS[Math.min(31, Math.floor(f * 31))];
      const h = (3 + clamp(val * 1.4) * R * .3) * V.ring, a = i / n * TAU - Math.PI / 2;
      ctx.strokeStyle = `rgba(${acc.cur.map(Math.round)},${.35 + .6 * clamp(val * 1.6)})`;
      ctx.beginPath(); ctx.moveTo(Math.cos(a) * rin, Math.sin(a) * rin); ctx.lineTo(Math.cos(a) * (rin + h), Math.sin(a) * (rin + h)); ctx.stroke();
    }
    ctx.restore();
  }
  // thinking: scanning arcs
  if (V.arcs > .01) {
    ctx.save(); ctx.translate(cx, cy); ctx.lineCap = "round";
    [[1.24, 2, .9, "227,199,102"], [1.33, 1.4, -1.3, "105,191,218"], [1.42, 1, 1.9, "255,190,110"]].forEach(([rr, w, sp3, col], i) => {
      ctx.strokeStyle = `rgba(${col},${.8 * V.arcs})`; ctx.lineWidth = w; const a = now / 1000 * sp3 * .15 + i;
      ctx.beginPath(); ctx.arc(0, 0, R * rr, a, a + 1.5); ctx.stroke(); ctx.beginPath(); ctx.arc(0, 0, R * rr, a + 3.3, a + 4.2); ctx.stroke();
    });
    ctx.restore();
  }
  // speaking: ripples; error: red pulse
  if (state === "speaking" && now - lastRipple > 900) { ripples.push(now); lastRipple = now; }
  ripples = ripples.filter((t) => now - t < 2400);
  for (const t of ripples) { const k = (now - t) / 2400; ctx.strokeStyle = `rgba(255,190,110,${.35 * (1 - k)})`; ctx.lineWidth = 1.4; ctx.beginPath(); ctx.arc(cx, cy, R * (1.1 + k * .9), 0, TAU); ctx.stroke(); }
  if (V.err > .01) { ctx.strokeStyle = `rgba(229,103,79,${V.err * (.4 + .3 * Math.sin(now / 120))})`; ctx.lineWidth = 2; ctx.beginPath(); ctx.arc(cx, cy, R * 1.12, 0, TAU); ctx.stroke(); }

  if (G.lvl < 2) {
    ctx.globalCompositeOperation = "source-over";
    const proj = (x, y, z) => {
      const x1 = x * cyc - z * syc, z1 = x * syc + z * cyc, y2 = y * cp - z1 * sp, z2 = y * sp + z1 * cp, k = 1 / (1.9 - z2 * .5) * 1.9;
      return [cx + x1 * R * k, cy + y2 * R * k, z2];
    };
    // a fine latitude/longitude grid that turns with the globe
    ctx.lineWidth = 1;
    for (let m = 0; m < 8; m++) {
      const lon = m / 8 * Math.PI; ctx.beginPath(); let pen = false;
      for (let i = 0; i <= 36; i++) {
        const lat = -Math.PI / 2 + i / 36 * Math.PI, q = proj(Math.cos(lat) * Math.cos(lon), Math.sin(lat), Math.cos(lat) * Math.sin(lon));
        if (q[2] > -.05) { pen ? ctx.lineTo(q[0], q[1]) : ctx.moveTo(q[0], q[1]); pen = true; } else pen = false;
      }
      ctx.strokeStyle = `rgba(105,191,218,${.09 * bootE})`; ctx.stroke();
    }
    for (const lat of [-.9, -.45, 0, .45, .9]) {
      ctx.beginPath(); let pen = false;
      for (let i = 0; i <= 48; i++) {
        const lon = i / 48 * TAU, q = proj(Math.cos(lat) * Math.cos(lon), Math.sin(lat), Math.cos(lat) * Math.sin(lon));
        if (q[2] > -.05) { pen ? ctx.lineTo(q[0], q[1]) : ctx.moveTo(q[0], q[1]); pen = true; } else pen = false;
      }
      ctx.strokeStyle = `rgba(105,191,218,${.08 * bootE})`; ctx.stroke();
    }
    // pulses blooming on the surface, like signals being received
    if (now - lastPulse > (state === "idle" ? 1600 : 650)) {
      lastPulse = now; const i = Math.floor(Math.random() * G.pts.length); if (sz[i] > .25) pulses.push({ i, t: now });
    }
    pulses = pulses.filter((q) => now - q.t < 1500);
    for (const q of pulses) {
      const k = (now - q.t) / 1500; ctx.strokeStyle = `rgba(${acc.cur.map(Math.round)},${.7 * (1 - k)})`; ctx.lineWidth = 1.3;
      ctx.beginPath(); ctx.arc(sx[q.i], sy[q.i], 3 + k * 24, 0, TAU); ctx.stroke();
      ctx.fillStyle = `rgba(255,236,190,${.9 * (1 - k)})`; ctx.fillRect(sx[q.i] - 1.5, sy[q.i] - 1.5, 3, 3);
    }
    // while it listens or thinks, particles stream in toward the core
    const flowAmt = Math.max(V.arcs, V.ring * .8);
    if (flowAmt > .02) {
      for (const f of flow) {
        f.r -= dt * (state === "thinking" || state === "speaking" ? .25 : 1) * f.v * (.6 + 1.4 * flowAmt); if (f.r < 1.08) { f.r = 1.9 + Math.random() * .7; f.a = Math.random() * TAU; }
        const px = cx + Math.cos(f.a + (1.9 - f.r) * .7) * R * f.r, py = cy + Math.sin(f.a + (1.9 - f.r) * .7) * R * f.r * .92;
        ctx.fillStyle = `rgba(${acc.cur.map(Math.round)},${.65 * flowAmt * clamp((1.9 - f.r) * 1.6)})`; ctx.fillRect(px - 1, py - 1, 2, 2);
      }
    }
    // a slowly turning dial of tick marks around everything
    ctx.save(); ctx.translate(cx, cy); ctx.rotate(-now / 11000); ctx.lineWidth = 1; ctx.beginPath();
    for (let i = 0; i < 120; i++) {
      const a = i / 120 * TAU, len = i % 10 === 0 ? 10 : i % 5 === 0 ? 6 : 3, r0 = R * 1.62;
      ctx.moveTo(Math.cos(a) * r0, Math.sin(a) * r0); ctx.lineTo(Math.cos(a) * (r0 + len), Math.sin(a) * (r0 + len));
    }
    ctx.strokeStyle = `rgba(150,178,188,${.32 * bootE})`; ctx.stroke(); ctx.restore();
    // a radar sweep passing over the globe
    if (ctx.createConicGradient) {
      const a0 = now / 1000 * .9, sweep = ctx.createConicGradient(a0, cx, cy);
      sweep.addColorStop(0, "rgba(105,191,218,0)"); sweep.addColorStop(.86, "rgba(105,191,218,0)"); sweep.addColorStop(1, `rgba(105,191,218,${.16 * bootE})`);
      ctx.save(); ctx.beginPath(); ctx.arc(cx, cy, R * 1.02, 0, TAU); ctx.clip(); ctx.fillStyle = sweep; ctx.fillRect(cx - R, cy - R, R * 2, R * 2); ctx.restore();
    }
    // tiny changing read-outs beside the orbiting markers
    ctx.font = "10px Consolas, monospace"; ctx.textBaseline = "middle";
    nodes.forEach(([nx, ny], i) => {
      const code = ((Math.floor(now / 480) * 2654435761 + i * 40503) >>> 0).toString(16).toUpperCase().padStart(8, "0").slice(0, 4);
      ctx.fillStyle = `rgba(150,200,215,${.38 * bootE})`; ctx.fillText("0x" + code, nx + 9, ny - 9);
    });
    // a quiet sonar ping now and then while resting
    if (state === "idle" && now - lastPing > 4200) { pings.push(now); lastPing = now; }
    pings = pings.filter((t) => now - t < 3200);
    for (const t of pings) { const k = (now - t) / 3200; ctx.strokeStyle = `rgba(105,191,218,${.2 * (1 - k)})`; ctx.lineWidth = 1.2; ctx.beginPath(); ctx.arc(cx, cy, R * (1.05 + k * 1.25), 0, TAU); ctx.stroke(); }
  }
  placeCallouts(cx, cy, R, nodes, ctx, bootE);
  setText("vMic", lv.toFixed(3));
}

/* leader lines and the floating read-outs */
const pos = {};
function place(id, x, y) {
  const e = $(id), w = e.offsetWidth, h = e.offsetHeight;
  x = clamp(x, 6, Math.max(6, W - w - 6)); y = clamp(y, 6, Math.max(6, H - h - 100));
  e.style.left = x + "px"; e.style.top = y + "px"; return { x, y, w, h };
}
function leader(ctx, x0, y0, x1, y1, a) {
  ctx.strokeStyle = `rgba(105,191,218,${.55 * a})`; ctx.lineWidth = 1; ctx.beginPath(); ctx.moveTo(x0, y0); ctx.lineTo(x1, y1); ctx.stroke();
  ctx.fillStyle = `rgba(105,191,218,${.9 * a})`; ctx.beginPath(); ctx.arc(x0, y0, 2.4, 0, TAU); ctx.fill();
}
function placeCallouts(cx, cy, R, nodes, ctx, a) {
  const m = place("cMic", cx + R * .95, cy - R * 1.28), s = place("cStt", cx - R * 2.15, cy - R * .5),
    r = place("cReply", cx + R * 1.5, cy + R * .45), n = place("cNet", cx - R * 1.45, cy + R * 1.18);
  leader(ctx, cx + R * .38, cy - R * .5, m.x, m.y + m.h * .5, a);
  leader(ctx, nodes[0] ? nodes[0][0] : cx - R, nodes[0] ? nodes[0][1] : cy, s.x + s.w, s.y + s.h * .6, a);
  leader(ctx, cx + R * .78, cy + R * .3, r.x, r.y + r.h * .5, a);
  leader(ctx, cx - R * .5, cy + R * .78, n.x + n.w * .5, n.y, a);
}

/* ---------------------------------------------------------------- voice wave and CPU trace */
const wv = $("wave"), wctx = wv.getContext("2d"), WN = 56, wbars = new Array(WN).fill(0);
function frameWave(now, dt) {
  const w = wv.clientWidth, h = wv.clientHeight, d = Math.min(devicePixelRatio || 1, 1.5);
  if (wv.width !== Math.round(w * d)) { wv.width = Math.round(w * d); wv.height = Math.round(h * d); }
  const c = wctx; c.setTransform(d, 0, 0, d, 0, 0); c.clearRect(0, 0, w, h);
  const spec = S && S.spectrum.length ? S.spectrum : null, lv = S ? S.level : 0, active = S && S.state !== "idle";
  const gap = w / WN, g = c.createLinearGradient(0, 0, w, 0);
  g.addColorStop(0, "rgb(105,191,218)"); g.addColorStop(.55, `rgb(${acc.cur.map(Math.round)})`); g.addColorStop(1, "rgb(232,146,58)");
  c.fillStyle = g; c.lineCap = "round";
  for (let i = 0; i < WN; i++) {
    const f = i / (WN - 1), tgt = spec ? spec[Math.floor(Math.abs(f * 2 - 1) * (spec.length - 1))] : active ? lv * (.4 + .6 * Math.abs(Math.sin(now / 190 + i * .45))) : .05 + .035 * Math.sin(now / 700 + i * .4);
    wbars[i] = lerp(wbars[i], clamp(tgt), ease(dt, tgt > wbars[i] ? 26 : 8));
    const sm = (wbars[Math.max(0, i - 1)] + wbars[i] * 2 + wbars[Math.min(WN - 1, i + 1)]) / 4, bh = 3 + sm * (h - 8), x = gap * (i + .5);
    c.globalAlpha = .45 + .55 * sm; c.beginPath(); c.roundRect(x - 1.5, h / 2 - bh / 2, 3, bh, 1.5); c.fill();
  }
  c.globalAlpha = 1;
}
const sk = $("spark"), skc = sk.getContext("2d");
function frameSpark() {
  const w = sk.clientWidth, h = sk.clientHeight, d = Math.min(devicePixelRatio || 1, 1.5);
  if (sk.width !== Math.round(w * d)) { sk.width = Math.round(w * d); sk.height = Math.round(h * d); }
  skc.setTransform(d, 0, 0, d, 0, 0); skc.clearRect(0, 0, w, h);
  const hist = S ? S.cpu_hist : []; if (hist.length < 2) return;
  const pts = hist.map((v, i) => [i / (hist.length - 1) * w, h - 3 - clamp(v / 100) * (h - 8)]);
  skc.beginPath(); skc.moveTo(pts[0][0], pts[0][1]);
  for (let i = 1; i < pts.length - 1; i++) { const mx = (pts[i][0] + pts[i + 1][0]) / 2, my = (pts[i][1] + pts[i + 1][1]) / 2; skc.quadraticCurveTo(pts[i][0], pts[i][1], mx, my); }
  skc.lineTo(pts[pts.length - 1][0], pts[pts.length - 1][1]);
  skc.strokeStyle = "rgba(148,175,82,.95)"; skc.lineWidth = 1.6; skc.stroke();
  skc.lineTo(w, h); skc.lineTo(0, h); skc.closePath();
  const g = skc.createLinearGradient(0, 0, 0, h); g.addColorStop(0, "rgba(148,175,82,.28)"); g.addColorStop(1, "rgba(148,175,82,0)"); skc.fillStyle = g; skc.fill();
}

/* ---------------------------------------------------------------- the display loop */
let last = null, warned = false, lastWave = 0, lastSparkSig = "", frames = 0;
function safely(fn, ...args) {
  try { fn(...args); } catch (e) { if (!warned) { warned = true; console.error("HUD frame error:", e); } }   // one bad frame never stops the animation
}
function frameGap() {                                                  // ms between drawn frames
  const busy = S && (S.state !== "idle" || S.level > .02);
  if (document.hidden) return 1000;
  if (document.body.classList.contains("modal-open")) return 200;
  if (S && S.perf === "low") return busy ? 80 : 250;
  if (S && (S.state === "listening" || S.state === "speaking")) return 16;   // full smoothness during a conversation
  if (busy) return 33;
  return document.hasFocus() ? 66 : 250;
}
function governor(costMs) {
  G.cost = lerp(G.cost, costMs, .08);
  const mode = S ? S.perf : "auto";
  document.body.classList.toggle("lite", mode === "low");
  if (mode === "low") G.lvl = 2; else if (mode === "high") G.lvl = 0;
  else if (++frames % 30 === 0) {
    if (G.cost > 9 && G.lvl < 3) G.lvl++; else if (G.cost < 3.5 && G.lvl > 1) G.lvl--;     // lighten when it costs too much, restore when cheap
  }
  if (mode !== "high") G.lvl = Math.max(1, G.lvl);                    // auto: lighter detail pays for the smoother motion
  G.stride = [1, 2, 2, 3][G.lvl];
  const want = G.lvl >= 1 ? 1 : 1.5;
  if (want !== dprLevel) { dprLevel = want; fit(); }
}
/* ---- halftone sphere from the app icon, moved by flowing waves ---- */
const ICO_D=[[430,176,7.0],[451,176,9.2],[492,177,3.6],[513,176,6.7],[533,176,9.2],[554,176,9.4],[595,176,2.0],[472,177,5.7],[575,177,5.4],[369,197,2.8],[390,197,5.4],[410,197,9.2],[431,197,11.2],[451,197,8.5],[472,197,5.0],[492,197,5.0],[513,197,9.8],[534,197,10.6],[554,197,8.5],[575,197,5.7],[595,197,4.0],[616,197,5.0],[636,197,3.6],[328,217,2.2],[348,217,3.6],[369,218,5.0],[390,217,8.5],[410,217,11.4],[431,217,10.3],[452,218,5.7],[472,218,3.6],[492,217,7.6],[534,217,8.9],[575,218,3.2],[595,217,5.7],[616,217,8.0],[636,217,8.0],[657,217,7.3],[678,218,3.6],[513,218,10.8],[554,218,5.7],[307,238,2.8],[328,238,5.0],[348,238,6.3],[369,238,9.2],[390,238,11.7],[410,238,10.8],[431,238,7.2],[451,238,4.0],[472,238,6.1],[492,238,10.6],[513,238,10.8],[534,238,6.7],[554,238,4.0],[575,238,5.7],[595,238,8.5],[616,238,8.9],[637,238,8.0],[657,238,7.6],[678,238,6.7],[698,238,5.8],[287,258,5.4],[307,258,7.6],[328,258,8.5],[348,258,10.6],[369,258,11.4],[390,258,10.4],[410,258,7.6],[431,259,3.2],[452,258,5.0],[472,258,8.9],[513,258,7.8],[534,259,3.6],[575,258,8.1],[595,258,8.9],[616,258,7.8],[636,258,6.7],[657,258,6.4],[677,258,6.4],[698,258,6.3],[719,258,6.0],[492,259,10.6],[554,259,5.0],[266,279,7.2],[287,279,10.8],[307,279,11.7],[328,279,11.4],[348,279,11.0],[369,279,9.2],[389,279,6.3],[410,279,4.5],[430,279,5.0],[451,279,8.2],[472,279,11.2],[492,279,8.9],[513,279,5.0],[534,279,4.0],[554,279,7.2],[574,279,9.2],[595,279,8.5],[616,279,6.3],[636,279,5.1],[657,279,6.4],[678,279,6.3],[698,279,6.3],[718,279,5.7],[739,279,5.7],[245,300,7.0],[266,300,10.6],[286,299,9.4],[307,300,8.6],[328,300,8.0],[348,300,5.7],[369,300,4.0],[389,300,4.0],[410,300,5.4],[431,299,8.5],[451,299,11.2],[472,300,9.8],[534,299,6.4],[554,299,9.8],[574,300,8.5],[595,299,6.3],[636,300,5.8],[657,300,6.3],[677,300,6.1],[698,300,5.8],[719,300,5.4],[739,300,5.4],[760,300,5.0],[492,300,5.8],[513,300,4.0],[533,300,6.4],[616,300,4.2],[225,320,2.0],[245,320,5.0],[266,320,4.5],[286,320,3.6],[307,320,4.0],[327,320,4.0],[348,320,5.0],[369,320,6.1],[389,320,7.8],[410,320,10.2],[431,320,11.2],[451,320,9.8],[472,320,5.8],[492,320,3.6],[513,320,6.7],[534,320,9.0],[554,320,9.2],[574,320,6.3],[595,320,4.1],[616,320,5.7],[636,320,6.7],[657,320,6.3],[677,320,6.1],[698,320,6.0],[718,320,5.4],[739,320,5.7],[760,320,5.0],[780,320,5.0],[224,340,3.6],[245,340,5.0],[286,340,7.2],[307,340,8.1],[328,340,8.1],[348,340,9.4],[390,340,10.8],[410,340,10.8],[431,340,8.1],[451,340,5.4],[472,340,4.0],[492,340,6.7],[513,340,9.5],[554,340,7.0],[574,340,4.0],[595,340,5.7],[616,340,6.7],[636,340,6.7],[657,340,6.0],[677,340,5.7],[698,340,5.7],[718,340,5.4],[739,340,5.4],[760,340,5.0],[780,340,5.0],[266,341,5.8],[369,341,10.8],[533,341,9.2],[801,341,2.2],[204,362,2.8],[224,361,7.2],[245,361,10.0],[266,361,11.3],[286,361,11.2],[307,361,11.3],[328,361,11.2],[348,361,10.8],[369,361,9.8],[390,361,8.0],[410,361,6.1],[431,361,4.1],[451,361,5.0],[472,361,7.1],[492,361,10.0],[513,361,10.0],[533,361,7.0],[554,361,4.5],[575,361,5.8],[595,361,7.1],[616,361,6.7],[636,361,6.3],[657,361,6.3],[677,361,5.8],[698,361,5.8],[718,361,5.4],[739,361,5.4],[760,361,5.0],[780,361,5.0],[801,361,4.1],[245,382,10.6],[760,382,4.2],[204,382,7.2],[225,382,11.2],[266,382,8.9],[286,382,7.0],[307,382,6.4],[328,382,5.0],[348,382,4.1],[369,382,4.0],[389,382,4.0],[410,382,5.0],[431,382,6.4],[451,382,8.5],[472,382,10.0],[492,382,9.2],[513,382,7.0],[533,382,4.1],[554,382,5.7],[575,382,7.0],[595,382,6.7],[615,382,6.3],[636,382,5.8],[657,382,5.8],[677,382,5.7],[698,382,5.4],[718,382,5.1],[739,382,5.4],[780,382,5.0],[800,382,4.1],[820,382,2.8],[204,402,11.0],[224,402,10.6],[245,402,6.4],[266,402,5.0],[286,402,3.6],[307,402,4.5],[328,402,5.0],[348,402,6.7],[369,402,7.6],[389,402,8.0],[410,402,9.4],[431,402,10.3],[451,402,10.2],[472,402,8.5],[492,402,6.3],[513,402,4.1],[534,402,5.7],[554,402,7.6],[575,402,7.1],[595,402,6.7],[616,402,6.0],[636,402,5.8],[657,402,5.8],[678,402,5.4],[698,402,5.4],[718,402,5.0],[739,402,5.0],[759,402,4.5],[780,402,4.2],[801,402,4.1],[821,402,3.6],[534,422,7.1],[574,422,6.3],[657,422,5.7],[677,422,5.4],[718,422,5.0],[739,422,5.0],[760,422,4.2],[821,422,3.6],[184,423,5.8],[204,423,10.2],[225,423,5.8],[245,423,4.0],[266,423,5.8],[286,423,7.8],[307,423,9.5],[328,423,10.6],[348,423,11.2],[369,423,10.8],[390,423,10.3],[410,423,9.8],[431,423,8.2],[451,423,6.3],[472,423,5.0],[492,423,5.0],[513,423,6.7],[554,423,7.6],[595,423,6.3],[616,423,6.1],[636,423,5.7],[698,423,5.4],[780,423,4.5],[800,423,4.0],[184,443,7.6],[204,443,5.1],[224,444,3.6],[245,443,7.6],[266,443,10.0],[286,443,10.6],[307,443,10.3],[328,443,8.5],[348,444,7.2],[369,443,6.7],[390,444,5.0],[410,444,4.5],[451,444,4.5],[472,443,6.1],[492,444,7.0],[513,443,7.6],[533,443,7.1],[554,444,6.7],[575,443,6.3],[595,443,6.0],[616,443,5.8],[636,444,5.4],[657,443,5.4],[677,443,5.0],[698,444,5.0],[718,443,4.5],[739,443,5.0],[760,444,4.1],[780,443,4.1],[800,443,4.0],[821,444,3.6],[841,443,2.8],[431,444,4.1],[841,464,2.8],[184,464,5.0],[204,464,5.0],[225,464,8.0],[245,464,10.6],[266,464,10.6],[286,464,8.0],[307,464,6.3],[328,464,5.0],[348,464,4.5],[369,464,5.0],[390,464,5.0],[410,464,7.0],[431,464,7.8],[451,464,7.8],[472,464,8.1],[492,464,7.6],[513,464,7.6],[534,464,6.7],[554,464,6.7],[574,464,5.8],[595,464,6.0],[616,464,5.7],[636,464,5.7],[657,464,5.4],[677,464,5.0],[698,464,5.0],[718,464,4.5],[739,464,4.5],[760,464,4.0],[780,464,4.2],[800,464,3.6],[821,464,3.6],[183,484,4.0],[204,484,8.0],[225,484,10.8],[245,484,9.4],[286,484,4.0],[307,484,4.1],[328,484,5.7],[348,484,7.6],[369,484,8.2],[390,484,8.1],[410,484,8.5],[431,484,8.2],[451,484,7.8],[472,484,7.6],[492,484,7.0],[513,484,6.7],[533,484,6.7],[554,484,6.3],[575,484,6.3],[595,484,5.8],[616,484,5.7],[636,484,5.4],[657,484,5.4],[678,484,5.0],[698,484,5.0],[718,484,4.5],[739,484,4.5],[760,484,4.0],[780,484,4.0],[800,484,3.6],[821,484,3.2],[841,484,3.0],[266,485,6.7],[307,505,7.6],[348,504,8.5],[390,504,7.8],[410,504,7.8],[492,504,6.3],[183,505,6.4],[204,505,10.8],[225,505,10.0],[245,505,6.3],[266,505,3.6],[286,505,5.0],[327,505,8.5],[369,505,8.2],[389,505,7.8],[431,505,7.6],[451,505,7.2],[472,505,6.7],[513,505,6.7],[533,505,6.3],[554,505,6.1],[575,505,5.7],[595,505,5.8],[616,505,5.4],[636,505,5.4],[657,505,5.0],[677,505,5.0],[698,505,5.0],[718,505,4.1],[739,505,4.5],[760,505,3.6],[780,505,4.0],[800,505,3.6],[821,505,3.2],[841,505,2.8],[183,525,9.5],[204,525,10.6],[225,525,6.7],[245,525,3.6],[266,526,5.7],[286,525,8.5],[307,525,9.1],[328,525,8.5],[348,525,8.5],[369,525,8.1],[390,525,7.6],[410,525,7.6],[431,525,7.3],[451,525,7.0],[472,525,6.7],[492,525,6.3],[513,525,6.3],[533,525,5.8],[554,525,5.8],[575,525,5.7],[595,525,5.4],[616,525,5.0],[636,525,5.1],[657,525,5.0],[677,525,4.5],[698,525,4.1],[718,525,4.0],[739,525,3.6],[759,525,3.6],[780,525,3.6],[800,525,3.2],[821,526,2.8],[841,526,2.8],[390,545,7.2],[184,546,9.4],[204,546,7.2],[224,546,3.6],[245,546,6.0],[266,546,8.9],[286,546,8.9],[307,546,8.5],[328,546,8.0],[348,546,7.8],[369,546,7.8],[389,546,7.2],[410,546,7.2],[431,546,7.1],[451,546,7.0],[472,546,6.4],[492,546,6.3],[513,546,6.3],[533,546,5.7],[554,546,6.0],[575,546,5.7],[595,546,5.7],[616,546,5.0],[636,546,5.1],[657,546,5.0],[677,546,5.0],[698,546,4.2],[718,546,4.0],[739,546,4.0],[759,546,3.6],[780,546,3.2],[800,546,3.0],[820,546,2.8],[841,546,2.8],[184,566,6.3],[204,566,4.5],[225,566,5.0],[245,566,8.9],[266,566,8.9],[286,566,8.5],[307,566,8.5],[328,566,7.8],[348,566,7.6],[369,566,7.6],[390,566,7.1],[410,566,7.1],[431,566,6.7],[451,566,6.7],[472,566,6.3],[492,566,6.0],[513,566,5.8],[533,566,5.4],[554,566,5.4],[574,566,5.0],[595,566,5.0],[616,566,5.0],[636,566,5.0],[657,566,4.2],[677,566,4.1],[698,566,4.0],[718,566,3.6],[739,566,3.6],[759,566,3.2],[780,566,3.2],[800,566,2.8],[821,566,2.8],[840,566,2.2],[183,587,4.2],[204,587,4.2],[225,587,8.0],[245,587,9.2],[266,587,8.9],[286,587,8.1],[307,587,8.1],[328,587,7.8],[348,587,7.2],[369,587,7.3],[390,587,7.1],[410,587,7.0],[431,587,6.7],[451,587,6.3],[472,587,6.1],[492,587,5.8],[513,587,5.8],[533,587,5.7],[554,587,5.7],[574,587,5.0],[595,587,5.1],[616,587,5.0],[636,587,5.0],[657,587,4.5],[677,587,4.2],[698,587,4.0],[718,587,3.6],[739,587,3.6],[759,587,3.0],[780,587,3.2],[800,587,2.8],[821,587,2.8],[840,587,2.2],[204,608,4.5],[224,607,8.9],[245,607,8.9],[266,607,8.5],[286,608,7.8],[307,608,7.6],[348,608,7.1],[369,608,7.0],[390,607,6.7],[410,607,6.4],[431,608,6.1],[451,607,6.1],[472,608,5.7],[492,608,5.7],[513,608,5.4],[533,607,5.1],[554,608,5.0],[574,607,5.0],[595,607,5.0],[616,607,4.2],[636,607,4.5],[657,608,4.0],[677,607,4.0],[698,607,3.6],[718,607,3.6],[739,607,3.6],[759,608,2.8],[780,607,2.8],[800,607,2.8],[821,607,2.2],[328,608,7.6],[389,608,6.7],[204,628,6.4],[224,628,9.2],[245,628,8.6],[266,628,7.8],[286,628,7.6],[307,628,7.6],[328,628,7.2],[348,628,7.0],[369,628,7.1],[389,628,6.7],[410,628,6.3],[431,628,6.3],[451,628,6.1],[472,628,5.8],[492,628,5.7],[513,628,5.7],[533,628,5.4],[554,628,5.0],[574,628,5.0],[595,628,5.0],[616,628,4.5],[636,628,4.2],[657,628,4.1],[677,628,4.0],[698,628,3.6],[718,628,3.6],[739,628,3.6],[759,628,3.0],[780,628,3.0],[800,628,2.8],[821,628,2.8],[224,648,8.5],[245,648,8.1],[266,648,7.8],[286,648,7.6],[307,648,7.1],[328,648,7.1],[348,648,7.0],[369,648,6.7],[389,648,6.7],[410,648,6.3],[431,648,6.3],[451,648,5.8],[472,648,5.8],[492,648,5.7],[533,648,5.0],[554,648,5.0],[595,648,4.2],[657,648,4.0],[677,648,3.6],[698,648,3.2],[718,648,3.2],[739,648,3.0],[759,648,2.8],[780,648,2.8],[800,648,2.2],[820,648,2.0],[204,649,4.5],[513,649,5.4],[575,649,4.5],[616,649,4.1],[636,649,4.1],[224,669,7.6],[245,669,8.0],[266,669,8.0],[287,669,7.3],[307,669,7.2],[328,669,7.0],[348,669,7.0],[369,669,7.0],[390,669,6.3],[410,669,6.3],[430,669,5.8],[451,669,6.1],[472,669,5.8],[492,669,5.7],[513,669,5.7],[534,669,5.0],[554,669,5.0],[574,669,4.5],[595,669,4.5],[616,669,4.0],[636,669,4.1],[657,669,4.0],[677,669,3.6],[698,669,3.6],[718,669,3.2],[739,669,3.0],[759,669,2.8],[780,669,2.8],[800,669,2.8],[286,690,7.1],[307,690,7.0],[348,690,6.4],[369,690,6.3],[410,690,5.7],[431,690,5.7],[718,690,2.8],[759,690,2.2],[780,689,2.2],[225,690,3.0],[245,690,7.8],[266,690,7.6],[328,690,6.7],[390,690,6.1],[451,690,5.7],[472,690,5.4],[492,690,5.4],[513,690,5.4],[533,690,5.0],[554,690,5.0],[574,690,4.2],[595,690,4.5],[616,690,4.0],[636,690,4.0],[657,690,4.0],[677,690,3.6],[698,690,3.0],[739,690,2.8],[245,710,5.7],[513,710,5.0],[718,710,2.8],[266,710,7.6],[287,710,7.1],[307,710,7.1],[328,710,7.0],[348,710,6.7],[369,710,6.7],[389,710,6.3],[410,710,6.1],[431,710,5.8],[451,710,5.8],[472,710,5.7],[492,710,5.4],[533,710,5.0],[554,710,5.0],[574,710,4.1],[595,710,4.2],[616,710,4.0],[636,710,4.0],[657,710,3.6],[677,710,3.6],[698,710,3.0],[739,710,2.8],[759,710,2.8],[780,710,2.0],[266,730,6.0],[328,731,5.8],[369,730,5.8],[451,730,5.4],[472,730,5.0],[492,730,5.0],[533,730,4.5],[595,730,4.0],[616,730,3.6],[636,730,3.6],[698,730,2.8],[718,730,2.8],[739,730,2.8],[759,730,2.0],[286,731,7.0],[307,731,6.4],[348,731,6.3],[389,731,5.8],[410,731,5.7],[431,731,5.4],[513,731,5.0],[554,731,4.2],[574,731,4.1],[657,731,3.6],[677,731,3.2],[738,750,2.0],[286,751,6.7],[307,751,6.7],[328,751,6.3],[348,751,6.3],[369,751,6.1],[389,751,5.7],[410,751,5.7],[431,751,5.4],[451,752,5.0],[472,751,5.0],[492,751,5.0],[513,751,5.0],[533,751,4.5],[554,751,4.2],[574,751,4.0],[595,751,4.1],[616,751,3.6],[636,751,3.6],[657,751,3.2],[677,751,3.2],[698,751,2.8],[718,751,2.8],[307,771,5.0],[348,771,5.8],[370,772,5.4],[390,771,5.4],[410,772,5.0],[430,772,5.0],[451,771,5.0],[472,772,4.5],[492,772,4.5],[533,771,4.1],[554,772,4.0],[574,772,3.6],[595,771,4.0],[615,772,3.6],[636,771,3.2],[657,772,3.2],[677,772,2.8],[698,772,2.2],[719,771,2.0],[328,772,6.0],[513,772,4.5],[328,792,4.0],[348,792,5.8],[370,792,5.4],[390,792,5.4],[410,792,5.4],[430,792,5.0],[451,792,5.0],[472,792,5.0],[492,792,5.0],[513,792,4.5],[533,792,4.2],[554,792,4.2],[574,792,4.0],[595,792,4.0],[616,792,3.0],[636,792,3.6],[656,792,2.8],[677,792,2.8],[698,792,2.2],[369,812,4.2],[389,812,5.0],[410,812,5.0],[431,812,5.0],[451,812,4.5],[472,812,4.2],[492,812,4.1],[513,812,4.0],[534,812,3.6],[616,812,2.8],[636,812,2.8],[554,813,4.0],[575,813,3.6],[595,813,3.2],[656,813,2.0],[410,833,3.2],[431,833,4.5],[451,833,5.0],[472,833,4.2],[492,833,4.2],[513,833,4.1],[533,833,4.0],[554,833,3.6],[574,833,3.0],[595,833,3.2],[616,833,2.8],[472,853,2.2],[492,853,2.8],[512,853,2.8],[533,853,2.8],[554,853,2.8],[574,853,2.0]], icoW={amp:.3,t:0};
let icoInk="#f5f4f0";
function icoDraw(x,w,h,cy,s,t,amp,grow){x.fillStyle=icoInk;x.beginPath();
  for(const[px,py,r]of ICO_D){const u=px-512,v=py-512,a=Math.sin(u*.012+v*.006-t*1.8),b=Math.sin(v*.017-u*.004-t*1.15+a),
    X=w/2+(u*(2-grow)+b*7*amp)*s,Y=cy+(v*(2-grow)+a*16*amp)*s,R=Math.max(.3,r*(1+(a+b)*.4*amp)*s*grow);x.moveTo(X+R,Y);x.arc(X,Y,R,0,7)}x.fill()}
const icoCalm=matchMedia("(prefers-reduced-motion:reduce)").matches;
function frameDots(now,dt){
  const st=S?S.state:"idle",talk=st==="listening"||st==="speaking";
  // voice level: rises gently and falls more gently, so syllables swell instead of jerking
  const raw=Math.min(1,(S?S.level:0)*3),was=icoW.lv||0;
  icoW.lv=lerp(was,raw,ease(dt,raw>was?3.5:1.6));
  const goal=({idle:.25,listening:.45,thinking:.4,speaking:.5,confirming:.35}[st]||.3)+icoW.lv*.35;
  icoW.amp=lerp(icoW.amp,goal,ease(dt,2));
  icoW.spd=lerp(icoW.spd||.6,talk?.45:st==="thinking"?.8:.6,ease(dt,1.5));
  if(!icoCalm)icoW.t+=dt*icoW.spd;
  cx2.setTransform(DPR,0,0,DPR,0,0);cx2.clearRect(0,0,W,H);
  icoDraw(cx2,W,H,(H-90)/2,Math.max(.05,Math.min(W*.8,H-160)/720),icoW.t,icoW.amp,1);
}
function setTheme(m){document.documentElement.dataset.theme=m;icoInk=m==="light"?"#14171c":"#f5f4f0";try{localStorage.setItem("theme",m)}catch(e){}}
{let m="dark";try{m=localStorage.getItem("theme")||m}catch(e){}setTheme(m);
 const b=document.createElement("button");b.className="railbtn";b.textContent="Theme";
 b.onclick=()=>setTheme(document.documentElement.dataset.theme==="light"?"dark":"light");document.querySelector(".mark").append(b);
 const sp=$("boot"),cv=document.createElement("canvas"),word=document.createElement("b");cv.setAttribute("aria-hidden","true");
 [..."JARVIS"].forEach((ch,i)=>{const e=document.createElement("span");e.textContent=ch;e.style.animationDelay=(900+i*70)+"ms";word.append(e)});
 sp.replaceChildren(cv,word,Object.assign(document.createElement("small"),{textContent:"Your personal assistant"}),document.createElement("i"));
 const BOOT_DOTS=[[-0.236,-1.0,0.0209],[-0.173,-1.0,0.0275],[-0.05,-0.998,0.0108],[0.012,-0.999,0.02],[0.072,-1.0,0.0275],[0.134,-1.0,0.0282],[0.257,-0.999,0.006],[-0.11,-0.997,0.0169],[0.197,-0.997,0.0161],[-0.418,-0.937,0.0084],[-0.357,-0.937,0.0161],[-0.296,-0.937,0.0275],[-0.233,-0.937,0.0334],[-0.173,-0.937,0.0255],[-0.11,-0.937,0.0149],[-0.049,-0.937,0.0149],[0.012,-0.937,0.0294],[0.073,-0.937,0.0317],[0.134,-0.937,0.0253],[0.197,-0.937,0.0169],[0.257,-0.937,0.0119],[0.318,-0.937,0.0149],[0.379,-0.937,0.0108],[-0.54,-0.878,0.0067],[-0.481,-0.878,0.0108],[-0.418,-0.876,0.0149],[-0.357,-0.878,0.0255],[-0.296,-0.878,0.034],[-0.233,-0.878,0.0307],[-0.172,-0.876,0.0169],[-0.11,-0.876,0.0108],[-0.051,-0.878,0.0227],[0.074,-0.877,0.0267],[0.196,-0.876,0.0108],[0.257,-0.878,0.0169],[0.319,-0.878,0.0239],[0.381,-0.878,0.0239],[0.442,-0.878,0.0217],[0.503,-0.876,0.0108],[0.012,-0.875,0.0323],[0.134,-0.875,0.0169],[-0.603,-0.813,0.0084],[-0.542,-0.815,0.0149],[-0.481,-0.815,0.0189],[-0.418,-0.815,0.0275],[-0.355,-0.815,0.0348],[-0.296,-0.815,0.0323],[-0.233,-0.815,0.0215],[-0.173,-0.815,0.0119],[-0.11,-0.815,0.0182],[-0.051,-0.815,0.0317],[0.012,-0.815,0.0322],[0.075,-0.815,0.02],[0.134,-0.815,0.0119],[0.197,-0.815,0.0169],[0.257,-0.815,0.0253],[0.319,-0.815,0.0267],[0.382,-0.815,0.0239],[0.442,-0.815,0.0227],[0.503,-0.815,0.02],[0.564,-0.815,0.0174],[0.627,-0.815,0.0042],[-0.663,-0.755,0.0161],[-0.603,-0.754,0.0227],[-0.54,-0.755,0.0253],[-0.481,-0.755,0.0317],[-0.418,-0.754,0.034],[-0.355,-0.754,0.0312],[-0.296,-0.755,0.0227],[-0.234,-0.753,0.0108],[-0.172,-0.754,0.0149],[-0.11,-0.755,0.0267],[0.012,-0.754,0.0233],[0.074,-0.753,0.0119],[0.196,-0.754,0.0241],[0.257,-0.755,0.0267],[0.319,-0.754,0.0233],[0.379,-0.754,0.02],[0.442,-0.755,0.0191],[0.501,-0.755,0.0191],[0.564,-0.755,0.0189],[0.627,-0.755,0.0179],[0.687,-0.755,0.0042],[-0.049,-0.752,0.0317],[0.134,-0.752,0.0149],[0.748,-0.694,0.0042],[-0.725,-0.693,0.0215],[-0.663,-0.693,0.0323],[-0.603,-0.693,0.0348],[-0.54,-0.693,0.034],[-0.481,-0.693,0.033],[-0.418,-0.693,0.0275],[-0.358,-0.693,0.0189],[-0.296,-0.693,0.0133],[-0.234,-0.693,0.0149],[-0.173,-0.693,0.0246],[-0.11,-0.693,0.0334],[-0.049,-0.693,0.0267],[0.012,-0.693,0.0149],[0.073,-0.693,0.0119],[0.134,-0.693,0.0215],[0.196,-0.693,0.0275],[0.257,-0.693,0.0253],[0.318,-0.693,0.0189],[0.379,-0.693,0.0152],[0.442,-0.693,0.0191],[0.503,-0.693,0.0189],[0.564,-0.693,0.0189],[0.624,-0.693,0.0169],[0.687,-0.693,0.0169],[-0.788,-0.631,0.0209],[-0.725,-0.631,0.0317],[-0.666,-0.633,0.0282],[-0.603,-0.631,0.0257],[-0.54,-0.631,0.0239],[-0.481,-0.631,0.0169],[-0.418,-0.631,0.0119],[-0.358,-0.631,0.0119],[-0.296,-0.631,0.0161],[-0.233,-0.633,0.0253],[-0.173,-0.633,0.0334],[-0.11,-0.631,0.0294],[0.075,-0.633,0.0191],[0.134,-0.633,0.0294],[0.196,-0.631,0.0253],[0.257,-0.633,0.0189],[0.38,-0.631,0.0174],[0.442,-0.631,0.0189],[0.501,-0.631,0.0182],[0.564,-0.631,0.0174],[0.626,-0.631,0.0169],[0.687,-0.631,0.0161],[0.748,-0.631,0.0149],[-0.051,-0.63,0.0174],[0.012,-0.63,0.0119],[0.072,-0.63,0.0191],[0.318,-0.63,0.0127],[-0.848,-0.57,0.006],[-0.788,-0.57,0.0149],[-0.725,-0.57,0.0133],[-0.664,-0.57,0.0108],[-0.603,-0.57,0.0119],[-0.543,-0.57,0.0119],[-0.481,-0.57,0.0149],[-0.418,-0.57,0.0182],[-0.358,-0.57,0.0233],[-0.296,-0.57,0.0304],[-0.233,-0.57,0.0334],[-0.173,-0.57,0.0294],[-0.11,-0.57,0.0174],[-0.049,-0.57,0.0108],[0.012,-0.57,0.02],[0.075,-0.57,0.0269],[0.134,-0.57,0.0275],[0.196,-0.57,0.0189],[0.257,-0.57,0.0123],[0.319,-0.57,0.0169],[0.379,-0.57,0.02],[0.442,-0.57,0.0189],[0.501,-0.57,0.0182],[0.564,-0.57,0.0179],[0.625,-0.57,0.0161],[0.687,-0.57,0.0169],[0.748,-0.57,0.0149],[0.809,-0.57,0.0149],[-0.849,-0.509,0.0108],[-0.788,-0.509,0.0149],[-0.666,-0.51,0.0215],[-0.603,-0.51,0.0241],[-0.542,-0.51,0.0241],[-0.481,-0.51,0.0282],[-0.356,-0.509,0.0323],[-0.296,-0.51,0.0322],[-0.233,-0.509,0.0241],[-0.173,-0.51,0.0161],[-0.11,-0.509,0.0119],[-0.051,-0.51,0.02],[0.012,-0.51,0.0283],[0.134,-0.51,0.0209],[0.195,-0.509,0.0119],[0.257,-0.51,0.0169],[0.318,-0.509,0.02],[0.379,-0.51,0.02],[0.442,-0.51,0.0179],[0.502,-0.509,0.0169],[0.564,-0.51,0.0169],[0.624,-0.51,0.0161],[0.687,-0.51,0.0161],[0.748,-0.509,0.0149],[0.809,-0.51,0.0149],[-0.725,-0.507,0.0174],[-0.418,-0.507,0.0322],[0.072,-0.507,0.0275],[0.872,-0.507,0.0067],[-0.91,-0.446,0.0084],[-0.851,-0.448,0.0215],[-0.788,-0.448,0.0299],[-0.725,-0.448,0.0338],[-0.664,-0.448,0.0334],[-0.603,-0.448,0.0338],[-0.54,-0.448,0.0334],[-0.481,-0.448,0.0323],[-0.418,-0.448,0.0294],[-0.357,-0.448,0.0239],[-0.296,-0.448,0.0182],[-0.233,-0.448,0.0123],[-0.173,-0.448,0.0149],[-0.11,-0.448,0.0211],[-0.051,-0.448,0.0299],[0.012,-0.448,0.0299],[0.072,-0.448,0.0209],[0.134,-0.448,0.0133],[0.197,-0.448,0.0174],[0.257,-0.448,0.0211],[0.318,-0.448,0.02],[0.379,-0.448,0.0189],[0.442,-0.448,0.0189],[0.501,-0.448,0.0174],[0.564,-0.448,0.0174],[0.625,-0.448,0.0161],[0.687,-0.448,0.0161],[0.748,-0.448,0.0149],[0.809,-0.448,0.0149],[0.871,-0.447,0.0123],[-0.788,-0.387,0.0317],[0.748,-0.386,0.0133],[-0.91,-0.385,0.0215],[-0.848,-0.385,0.0334],[-0.725,-0.385,0.0267],[-0.664,-0.385,0.0209],[-0.603,-0.385,0.0191],[-0.542,-0.385,0.0149],[-0.481,-0.385,0.0123],[-0.418,-0.385,0.0119],[-0.358,-0.385,0.0119],[-0.296,-0.385,0.0149],[-0.233,-0.385,0.0191],[-0.173,-0.385,0.0253],[-0.11,-0.385,0.0299],[-0.051,-0.385,0.0275],[0.012,-0.385,0.0209],[0.072,-0.385,0.0123],[0.134,-0.385,0.0169],[0.197,-0.385,0.0209],[0.257,-0.385,0.02],[0.316,-0.385,0.0189],[0.381,-0.385,0.0174],[0.442,-0.385,0.0174],[0.501,-0.385,0.0169],[0.564,-0.385,0.0161],[0.624,-0.385,0.0152],[0.687,-0.385,0.0161],[0.809,-0.385,0.0149],[0.87,-0.385,0.0123],[0.93,-0.385,0.0084],[-0.91,-0.325,0.033],[-0.851,-0.325,0.0317],[-0.788,-0.325,0.0191],[-0.725,-0.325,0.0149],[-0.665,-0.324,0.0108],[-0.603,-0.324,0.0133],[-0.542,-0.324,0.0149],[-0.481,-0.325,0.02],[-0.418,-0.325,0.0227],[-0.358,-0.325,0.0239],[-0.296,-0.325,0.0282],[-0.233,-0.325,0.0307],[-0.173,-0.325,0.0304],[-0.11,-0.325,0.0255],[-0.051,-0.325,0.0189],[0.012,-0.325,0.0123],[0.073,-0.325,0.0169],[0.134,-0.325,0.0227],[0.197,-0.325,0.0211],[0.257,-0.325,0.02],[0.319,-0.325,0.0179],[0.379,-0.325,0.0174],[0.442,-0.325,0.0174],[0.503,-0.325,0.0161],[0.564,-0.325,0.0161],[0.625,-0.325,0.0149],[0.687,-0.325,0.0149],[0.746,-0.325,0.0133],[0.809,-0.325,0.0127],[0.872,-0.325,0.0123],[0.931,-0.325,0.0108],[0.073,-0.264,0.0211],[0.196,-0.264,0.0189],[0.442,-0.264,0.0169],[0.501,-0.264,0.0161],[0.624,-0.264,0.0149],[0.687,-0.264,0.0149],[0.748,-0.265,0.0127],[0.931,-0.264,0.0108],[-0.972,-0.263,0.0174],[-0.91,-0.263,0.0304],[-0.848,-0.263,0.0174],[-0.788,-0.263,0.0119],[-0.725,-0.263,0.0174],[-0.664,-0.263,0.0233],[-0.603,-0.263,0.0283],[-0.54,-0.263,0.0317],[-0.481,-0.263,0.0334],[-0.418,-0.263,0.0322],[-0.355,-0.263,0.0307],[-0.296,-0.263,0.0294],[-0.233,-0.263,0.0246],[-0.173,-0.263,0.0189],[-0.11,-0.263,0.0149],[-0.051,-0.263,0.0149],[0.012,-0.263,0.02],[0.134,-0.263,0.0227],[0.257,-0.263,0.0189],[0.319,-0.263,0.0182],[0.379,-0.263,0.0169],[0.564,-0.263,0.0161],[0.809,-0.263,0.0133],[0.87,-0.263,0.0119],[0.99,-0.263,0.0042],[-0.97,-0.203,0.0227],[-0.91,-0.203,0.0152],[-0.849,-0.201,0.0108],[-0.788,-0.203,0.0227],[-0.725,-0.203,0.0299],[-0.664,-0.203,0.0317],[-0.603,-0.203,0.0307],[-0.541,-0.202,0.0253],[-0.481,-0.201,0.0215],[-0.418,-0.203,0.02],[-0.357,-0.201,0.0149],[-0.296,-0.201,0.0133],[-0.173,-0.201,0.0133],[-0.11,-0.203,0.0182],[-0.049,-0.201,0.0209],[0.012,-0.203,0.0227],[0.072,-0.203,0.0211],[0.134,-0.201,0.02],[0.197,-0.203,0.0189],[0.257,-0.203,0.0179],[0.319,-0.203,0.0174],[0.381,-0.201,0.0161],[0.442,-0.203,0.0161],[0.502,-0.202,0.0149],[0.564,-0.201,0.0149],[0.624,-0.203,0.0133],[0.687,-0.203,0.0149],[0.748,-0.201,0.0123],[0.809,-0.203,0.0123],[0.869,-0.203,0.0119],[0.931,-0.201,0.0108],[0.991,-0.203,0.0084],[-0.233,-0.2,0.0123],[0.992,-0.141,0.0084],[-0.972,-0.14,0.0149],[-0.91,-0.14,0.0149],[-0.848,-0.14,0.0239],[-0.788,-0.14,0.0317],[-0.725,-0.14,0.0317],[-0.664,-0.14,0.0239],[-0.603,-0.14,0.0189],[-0.54,-0.14,0.0149],[-0.481,-0.14,0.0133],[-0.418,-0.14,0.0149],[-0.357,-0.14,0.0149],[-0.296,-0.14,0.0209],[-0.233,-0.14,0.0233],[-0.173,-0.14,0.0233],[-0.11,-0.14,0.0241],[-0.051,-0.14,0.0227],[0.012,-0.14,0.0227],[0.073,-0.14,0.02],[0.134,-0.14,0.02],[0.196,-0.14,0.0174],[0.257,-0.14,0.0179],[0.319,-0.14,0.0169],[0.379,-0.14,0.0169],[0.442,-0.14,0.0161],[0.501,-0.14,0.0149],[0.564,-0.14,0.0149],[0.625,-0.14,0.0133],[0.687,-0.14,0.0133],[0.748,-0.14,0.0119],[0.809,-0.14,0.0127],[0.87,-0.14,0.0108],[0.931,-0.14,0.0108],[-0.973,-0.081,0.0119],[-0.91,-0.081,0.0239],[-0.848,-0.081,0.0322],[-0.788,-0.081,0.0282],[-0.664,-0.079,0.0119],[-0.603,-0.079,0.0123],[-0.542,-0.079,0.0169],[-0.481,-0.079,0.0227],[-0.418,-0.081,0.0246],[-0.357,-0.081,0.0241],[-0.296,-0.081,0.0253],[-0.233,-0.081,0.0246],[-0.173,-0.081,0.0233],[-0.11,-0.081,0.0227],[-0.049,-0.081,0.0209],[0.012,-0.081,0.02],[0.072,-0.081,0.02],[0.134,-0.081,0.0189],[0.197,-0.081,0.0189],[0.257,-0.081,0.0174],[0.318,-0.081,0.0169],[0.379,-0.081,0.0161],[0.442,-0.081,0.0161],[0.503,-0.081,0.0149],[0.564,-0.081,0.0149],[0.625,-0.081,0.0133],[0.687,-0.081,0.0133],[0.748,-0.081,0.0119],[0.809,-0.081,0.0119],[0.87,-0.081,0.0108],[0.931,-0.081,0.0094],[0.991,-0.081,0.009],[-0.725,-0.078,0.02],[-0.602,-0.019,0.0227],[-0.481,-0.019,0.0253],[-0.355,-0.021,0.0233],[-0.296,-0.019,0.0233],[-0.051,-0.019,0.0189],[-0.973,-0.018,0.0191],[-0.91,-0.018,0.0323],[-0.848,-0.018,0.0299],[-0.788,-0.018,0.0189],[-0.727,-0.018,0.0108],[-0.666,-0.018,0.0149],[-0.543,-0.018,0.0253],[-0.418,-0.018,0.0246],[-0.358,-0.018,0.0233],[-0.233,-0.018,0.0227],[-0.173,-0.018,0.0215],[-0.11,-0.018,0.02],[0.012,-0.018,0.02],[0.072,-0.018,0.0189],[0.134,-0.018,0.0182],[0.197,-0.018,0.0169],[0.257,-0.018,0.0174],[0.319,-0.018,0.0161],[0.379,-0.018,0.0161],[0.442,-0.018,0.0149],[0.501,-0.018,0.0149],[0.564,-0.018,0.0149],[0.624,-0.018,0.0123],[0.687,-0.018,0.0133],[0.748,-0.018,0.0108],[0.809,-0.018,0.0119],[0.869,-0.018,0.0108],[0.931,-0.018,0.0094],[0.991,-0.018,0.0084],[-0.973,0.042,0.0283],[-0.91,0.042,0.0317],[-0.848,0.042,0.02],[-0.787,0.043,0.0108],[-0.725,0.043,0.0169],[-0.665,0.043,0.0253],[-0.603,0.042,0.027],[-0.542,0.042,0.0253],[-0.481,0.042,0.0253],[-0.418,0.042,0.0241],[-0.356,0.043,0.0227],[-0.296,0.042,0.0227],[-0.233,0.042,0.0217],[-0.173,0.042,0.0209],[-0.11,0.042,0.02],[-0.051,0.042,0.0189],[0.012,0.042,0.0189],[0.072,0.042,0.0174],[0.134,0.042,0.0174],[0.197,0.042,0.0169],[0.257,0.042,0.0161],[0.318,0.042,0.0149],[0.379,0.042,0.0152],[0.442,0.042,0.0149],[0.501,0.042,0.0133],[0.564,0.042,0.0123],[0.625,0.042,0.0119],[0.686,0.043,0.0108],[0.746,0.042,0.0108],[0.809,0.042,0.0108],[0.869,0.042,0.0094],[0.931,0.043,0.0084],[0.991,0.043,0.0084],[-0.355,0.101,0.0215],[-0.97,0.104,0.0282],[-0.91,0.104,0.0215],[-0.849,0.104,0.0108],[-0.788,0.104,0.0179],[-0.725,0.104,0.0267],[-0.666,0.104,0.0267],[-0.603,0.104,0.0253],[-0.54,0.104,0.0239],[-0.481,0.104,0.0233],[-0.418,0.104,0.0233],[-0.358,0.104,0.0215],[-0.296,0.104,0.0215],[-0.233,0.104,0.0211],[-0.173,0.104,0.0209],[-0.11,0.104,0.0191],[-0.051,0.104,0.0189],[0.012,0.104,0.0189],[0.072,0.104,0.0169],[0.134,0.104,0.0179],[0.197,0.104,0.0169],[0.257,0.104,0.0169],[0.318,0.104,0.0149],[0.379,0.104,0.0152],[0.442,0.104,0.0149],[0.501,0.104,0.0149],[0.564,0.104,0.0127],[0.625,0.104,0.0119],[0.687,0.104,0.0119],[0.746,0.104,0.0108],[0.809,0.104,0.0094],[0.869,0.104,0.009],[0.93,0.104,0.0084],[0.991,0.104,0.0084],[-0.972,0.164,0.0189],[-0.91,0.164,0.0133],[-0.848,0.164,0.0149],[-0.788,0.164,0.0267],[-0.727,0.164,0.0267],[-0.666,0.164,0.0255],[-0.603,0.164,0.0253],[-0.54,0.164,0.0233],[-0.481,0.164,0.0227],[-0.418,0.164,0.0227],[-0.357,0.164,0.0211],[-0.296,0.164,0.0211],[-0.233,0.164,0.02],[-0.173,0.164,0.02],[-0.11,0.164,0.0189],[-0.051,0.164,0.0179],[0.012,0.164,0.0174],[0.072,0.166,0.0161],[0.134,0.164,0.0161],[0.196,0.166,0.0149],[0.257,0.166,0.0149],[0.318,0.164,0.0149],[0.379,0.164,0.0149],[0.442,0.164,0.0127],[0.501,0.164,0.0123],[0.564,0.164,0.0119],[0.624,0.164,0.0108],[0.687,0.166,0.0108],[0.746,0.164,0.0094],[0.809,0.164,0.0094],[0.869,0.166,0.0084],[0.931,0.164,0.0084],[0.99,0.164,0.0067],[-0.973,0.227,0.0127],[-0.91,0.227,0.0127],[-0.848,0.227,0.0239],[-0.788,0.227,0.0275],[-0.725,0.227,0.0267],[-0.666,0.227,0.0241],[-0.603,0.227,0.0241],[-0.54,0.227,0.0233],[-0.481,0.227,0.0215],[-0.418,0.227,0.0217],[-0.357,0.227,0.0211],[-0.296,0.227,0.0209],[-0.233,0.227,0.02],[-0.173,0.227,0.0189],[-0.11,0.227,0.0182],[-0.051,0.227,0.0174],[0.012,0.227,0.0174],[0.072,0.227,0.0169],[0.134,0.227,0.0169],[0.196,0.227,0.0149],[0.257,0.227,0.0152],[0.319,0.227,0.0149],[0.379,0.227,0.0149],[0.442,0.227,0.0133],[0.501,0.227,0.0127],[0.564,0.227,0.0119],[0.625,0.227,0.0108],[0.687,0.227,0.0108],[0.746,0.227,0.009],[0.809,0.227,0.0094],[0.87,0.227,0.0084],[0.931,0.227,0.0084],[0.99,0.227,0.0067],[-0.973,0.287,0.0042],[-0.911,0.289,0.0149],[-0.85,0.288,0.0267],[-0.788,0.287,0.0267],[-0.725,0.287,0.0253],[-0.665,0.289,0.0233],[-0.603,0.288,0.0227],[-0.48,0.289,0.0211],[-0.418,0.288,0.0209],[-0.355,0.287,0.02],[-0.296,0.287,0.0191],[-0.234,0.289,0.0189],[-0.173,0.287,0.0182],[-0.11,0.288,0.0169],[-0.051,0.288,0.0169],[0.012,0.288,0.0161],[0.072,0.287,0.0152],[0.134,0.288,0.0149],[0.196,0.287,0.0149],[0.257,0.287,0.0149],[0.318,0.287,0.0127],[0.379,0.287,0.0133],[0.442,0.288,0.0119],[0.501,0.287,0.0119],[0.564,0.287,0.0108],[0.624,0.287,0.0108],[0.687,0.287,0.0108],[0.746,0.288,0.0084],[0.807,0.287,0.0084],[0.869,0.287,0.0084],[0.931,0.287,0.0067],[-0.54,0.29,0.0227],[-0.358,0.29,0.02],[-0.91,0.349,0.0191],[-0.851,0.349,0.0275],[-0.788,0.349,0.0257],[-0.725,0.349,0.0233],[-0.664,0.349,0.0227],[-0.603,0.349,0.0227],[-0.54,0.349,0.0215],[-0.481,0.349,0.0209],[-0.418,0.349,0.0211],[-0.358,0.349,0.02],[-0.296,0.349,0.0189],[-0.233,0.349,0.0189],[-0.173,0.349,0.0182],[-0.11,0.349,0.0174],[-0.051,0.349,0.0169],[0.012,0.349,0.0169],[0.072,0.349,0.0161],[0.134,0.349,0.0149],[0.194,0.349,0.0149],[0.257,0.349,0.0149],[0.319,0.349,0.0133],[0.379,0.349,0.0127],[0.442,0.349,0.0123],[0.501,0.349,0.0119],[0.564,0.349,0.0108],[0.624,0.349,0.0108],[0.687,0.349,0.0108],[0.746,0.349,0.009],[0.809,0.349,0.009],[0.869,0.349,0.0084],[0.931,0.349,0.0084],[-0.851,0.409,0.0255],[-0.788,0.41,0.0241],[-0.725,0.41,0.0233],[-0.666,0.409,0.0227],[-0.603,0.41,0.0211],[-0.542,0.41,0.0211],[-0.481,0.409,0.0209],[-0.418,0.41,0.02],[-0.358,0.409,0.02],[-0.296,0.409,0.0189],[-0.233,0.41,0.0189],[-0.173,0.41,0.0174],[-0.11,0.41,0.0174],[-0.051,0.41,0.0169],[0.073,0.41,0.0149],[0.134,0.41,0.0149],[0.257,0.41,0.0127],[0.442,0.41,0.0119],[0.501,0.41,0.0108],[0.564,0.41,0.0094],[0.624,0.41,0.0094],[0.687,0.41,0.009],[0.746,0.41,0.0084],[0.809,0.41,0.0084],[0.869,0.41,0.0067],[0.93,0.41,0.006],[-0.91,0.412,0.0133],[0.012,0.412,0.0161],[0.197,0.412,0.0133],[0.318,0.412,0.0123],[0.379,0.412,0.0123],[-0.849,0.472,0.0227],[-0.788,0.472,0.0239],[-0.725,0.472,0.0239],[-0.663,0.472,0.0217],[-0.603,0.472,0.0215],[-0.542,0.472,0.0209],[-0.481,0.472,0.0209],[-0.418,0.472,0.0209],[-0.357,0.472,0.0189],[-0.296,0.472,0.0189],[-0.234,0.472,0.0174],[-0.173,0.472,0.0182],[-0.11,0.472,0.0174],[-0.051,0.472,0.0169],[0.012,0.472,0.0169],[0.073,0.472,0.0149],[0.134,0.472,0.0149],[0.196,0.472,0.0133],[0.257,0.472,0.0133],[0.318,0.472,0.0119],[0.379,0.472,0.0123],[0.442,0.472,0.0119],[0.501,0.472,0.0108],[0.564,0.472,0.0108],[0.624,0.472,0.0094],[0.687,0.472,0.009],[0.746,0.472,0.0084],[0.809,0.472,0.0084],[0.869,0.472,0.0084],[-0.664,0.533,0.0211],[-0.603,0.533,0.0209],[-0.481,0.533,0.0191],[-0.418,0.533,0.0189],[-0.296,0.533,0.0169],[-0.233,0.533,0.0169],[0.625,0.533,0.0084],[0.746,0.533,0.0067],[0.809,0.531,0.0067],[-0.848,0.534,0.009],[-0.788,0.534,0.0233],[-0.725,0.534,0.0227],[-0.54,0.534,0.02],[-0.355,0.534,0.0182],[-0.173,0.534,0.0169],[-0.11,0.534,0.0161],[-0.051,0.534,0.0161],[0.012,0.534,0.0161],[0.072,0.534,0.0149],[0.134,0.534,0.0149],[0.194,0.534,0.0127],[0.257,0.534,0.0133],[0.319,0.534,0.0119],[0.379,0.534,0.0119],[0.442,0.534,0.0119],[0.501,0.534,0.0108],[0.564,0.534,0.009],[0.687,0.534,0.0084],[-0.788,0.593,0.0169],[0.012,0.593,0.0149],[0.625,0.593,0.0084],[-0.727,0.594,0.0227],[-0.663,0.594,0.0211],[-0.603,0.594,0.0211],[-0.54,0.594,0.0209],[-0.481,0.594,0.02],[-0.418,0.594,0.02],[-0.358,0.594,0.0189],[-0.296,0.594,0.0182],[-0.233,0.594,0.0174],[-0.173,0.594,0.0174],[-0.11,0.594,0.0169],[-0.051,0.594,0.0161],[0.072,0.594,0.0149],[0.134,0.594,0.0149],[0.196,0.594,0.0123],[0.257,0.594,0.0127],[0.318,0.594,0.0119],[0.379,0.594,0.0119],[0.442,0.594,0.0108],[0.501,0.594,0.0108],[0.564,0.594,0.009],[0.687,0.594,0.0084],[0.746,0.594,0.0084],[0.807,0.594,0.006],[-0.785,0.654,0.0042],[-0.725,0.655,0.0179],[-0.541,0.656,0.0182],[-0.418,0.655,0.0174],[-0.173,0.655,0.0161],[-0.112,0.655,0.0149],[-0.051,0.655,0.0149],[0.072,0.655,0.0133],[0.257,0.655,0.0119],[0.318,0.655,0.0108],[0.379,0.655,0.0108],[0.564,0.655,0.0084],[0.624,0.654,0.0084],[0.687,0.654,0.0084],[0.746,0.655,0.006],[-0.666,0.657,0.0209],[-0.603,0.657,0.0191],[-0.481,0.657,0.0189],[-0.358,0.657,0.0174],[-0.296,0.657,0.0169],[-0.233,0.657,0.0161],[0.012,0.657,0.0149],[0.134,0.657,0.0127],[0.194,0.657,0.0123],[0.442,0.657,0.0108],[0.501,0.657,0.0094],[0.685,0.715,0.006],[-0.725,0.716,0.0042],[-0.666,0.716,0.02],[-0.603,0.716,0.02],[-0.54,0.716,0.0189],[-0.481,0.716,0.0189],[-0.418,0.716,0.0182],[-0.358,0.716,0.0169],[-0.296,0.716,0.0169],[-0.233,0.716,0.0161],[-0.173,0.718,0.0149],[-0.11,0.716,0.0149],[-0.051,0.716,0.0149],[0.012,0.716,0.0149],[0.072,0.716,0.0133],[0.134,0.716,0.0127],[0.196,0.716,0.0119],[0.257,0.716,0.0123],[0.318,0.716,0.0108],[0.379,0.716,0.0108],[0.442,0.716,0.0094],[0.501,0.716,0.0094],[0.564,0.716,0.0084],[0.624,0.716,0.0084],[-0.603,0.776,0.0149],[-0.481,0.776,0.0174],[-0.416,0.778,0.0161],[-0.357,0.776,0.0161],[-0.294,0.778,0.0149],[-0.234,0.778,0.0149],[-0.172,0.777,0.0149],[-0.11,0.778,0.0133],[-0.051,0.778,0.0133],[0.072,0.776,0.0123],[0.134,0.778,0.0119],[0.196,0.778,0.0108],[0.257,0.776,0.0119],[0.316,0.778,0.0108],[0.379,0.776,0.0094],[0.442,0.778,0.0094],[0.501,0.778,0.0084],[0.563,0.778,0.0067],[0.626,0.777,0.006],[-0.54,0.779,0.0179],[0.012,0.779,0.0133],[-0.542,0.839,0.0119],[-0.481,0.839,0.0174],[-0.416,0.839,0.0161],[-0.357,0.839,0.0161],[-0.296,0.839,0.0161],[-0.234,0.839,0.0149],[-0.173,0.839,0.0149],[-0.11,0.839,0.0149],[-0.051,0.839,0.0149],[0.012,0.839,0.0133],[0.072,0.839,0.0127],[0.134,0.839,0.0127],[0.194,0.839,0.0119],[0.257,0.839,0.0119],[0.318,0.839,0.009],[0.379,0.839,0.0108],[0.44,0.839,0.0084],[0.501,0.839,0.0084],[0.564,0.839,0.0067],[-0.418,0.899,0.0127],[-0.358,0.9,0.0149],[-0.296,0.9,0.0149],[-0.233,0.9,0.0149],[-0.173,0.899,0.0133],[-0.11,0.899,0.0127],[-0.051,0.9,0.0123],[0.012,0.9,0.0119],[0.073,0.9,0.0108],[0.318,0.9,0.0084],[0.379,0.9,0.0084],[-0.478,0.901,0.0042],[0.134,0.901,0.0119],[0.197,0.901,0.0108],[0.257,0.901,0.0094],[0.44,0.901,0.006],[0.501,0.901,0.0042],[-0.296,0.961,0.0094],[-0.233,0.961,0.0133],[-0.173,0.961,0.0149],[-0.11,0.961,0.0127],[-0.051,0.961,0.0127],[0.012,0.961,0.0123],[0.072,0.961,0.0119],[0.134,0.961,0.0108],[0.196,0.961,0.009],[0.257,0.961,0.0094],[0.319,0.961,0.0084],[-0.11,1.021,0.0067],[-0.051,1.021,0.0084],[0.01,1.021,0.0084],[0.072,1.021,0.0084],[0.134,1.021,0.0084],[0.194,1.021,0.006]];
 let t0=0;const draw=t=>{if(sp.classList.contains("done"))return;if(introAt&&!t0)t0=t;
  const d=devicePixelRatio||1,w=cv.clientWidth,h=cv.clientHeight;if(cv.width!==Math.round(w*d)){cv.width=w*d;cv.height=h*d}
  const g=cv.getContext("2d");g.setTransform(d,0,0,d,0,0);g.clearRect(0,0,w,h);const R=w*.34,el=t0?t-t0:0;g.fillStyle=icoInk;g.beginPath();
  BOOT_DOTS.forEach(([u,v,z],i)=>{const k=Math.min(1,Math.max(0,(el-(i%97)*5)/1000)),e=1-Math.pow(1-k,4),a=i*2.4,f=(1-e)*w*.5,
   wv=Math.sin(u*2.6+v*1.8-el/320),x=w/2+u*R+Math.cos(a)*f,y=w/2+v*R+Math.sin(a)*f+wv*R*.03*e,r=Math.max(.3,z*R*(1+wv*.2))*e;g.moveTo(x+r,y);g.arc(x,y,r,0,7)});
  g.fill();requestAnimationFrame(draw)};requestAnimationFrame(draw)}
/* the intro starts only once the window is really on screen */
var introAt=0;
function startIntro(){if(introAt)return;requestAnimationFrame(()=>requestAnimationFrame(()=>{if(introAt)return;introAt=performance.now();$("boot").classList.add("go");const end=()=>S?$("boot").classList.add("done"):setTimeout(end,100);setTimeout(end,4200)}))}
startIntro();                   // play at once, while the rest of JARVIS loads
function loop(now) {
  requestAnimationFrame(loop);                                         // schedule first: nothing below can end the loop
  if (!$("boot").classList.contains("done")) return;                   // keep the intro smooth
  if (document.body.classList.contains("cam-open")) return;            // camera view: the dashboard is hidden, draw none of it
  if (last === null) last = now;
  if (now - last < frameGap() - 2) return;                             // frame pacing: do not redraw faster than needed
  const dt = clamp((now - last) / 1000, .001, .08); last = now;        // the first frame's clock can run slightly backwards
  const t0 = performance.now();
  safely(frameDots, now, dt);
  if (now - lastWave > 40) { lastWave = now; safely(frameWave, now, Math.min(.1, dt * 2)); }
  const sig = S ? S.cpu_hist.length + ":" + S.cpu_hist[S.cpu_hist.length - 1] : "";
  if (sig !== lastSparkSig) { lastSparkSig = sig; safely(frameSpark); }
  governor(performance.now() - t0);
  for (const id in tw) { const o = tw[id]; o.v = lerp(o.v, o.t, ease(dt, 7)); const html = o.fmt(o.v); if (shown["tw" + id] !== html) { shown["tw" + id] = html; $(id).innerHTML = html; } }
}

/* ---------------------------------------------------------------- controls */
$("cmdForm").addEventListener("submit", (e) => {
  e.preventDefault(); const box = $("cmd"), text = box.value.trim(); if (!text) return;
  box.value = ""; api("/api/input", { text }).catch(() => {});
});
$("btnMic").onclick = () => api("/api/mic", {}).catch(() => {});
$("askYes").onclick = () => api("/api/confirm", { yes: true }); $("askNo").onclick = () => api("/api/confirm", { yes: false });
$("camClose").onclick = closeCamera; $("camModal").addEventListener("mousedown", (e) => { if (e.target.id === "camModal") closeCamera(); });
$("camDownload").onclick = () => api("/api/camera/download", {}); $("camFind").onclick = () => api("/api/camera/list", {});
$("camStop").onclick = () => api("/api/camera/stop", {});
$("camSource").onchange = () => { $("camUrl").hidden = $("camSource").value !== "url"; };
$("camStart").onclick = async () => {
  const v = $("camSource").value, source = v === "url" ? $("camUrl").value.trim() : v;
  const r = await api("/api/camera/start", { source }).catch(() => null);
  if (r && !r.ok) note2("camMsg", r.message, "err"); else note2("camMsg", "", "");
};
$("optMouse").onchange = () => api("/api/camera/settings", { air_mouse: $("optMouse").checked });
$("optHold").oninput = () => setText("holdVal", Number($("optHold").value).toFixed(1) + " s");
$("optHold").onchange = () => api("/api/camera/settings", { hold: Number($("optHold").value) });
$("optStep").oninput = () => setText("stepVal", $("optStep").value + "%");
$("optStep").onchange = () => api("/api/camera/settings", { step: Number($("optStep").value) });
$("vcClose").onclick = closeVoice; $("voiceModal").addEventListener("mousedown", (e) => { if (e.target.id === "voiceModal") closeVoice(); });
$("vcDownload").onclick = () => api("/api/voice/download", {}); $("vcStart").onclick = () => api("/api/voice/enroll_start", {});
$("vcRecord").onclick = () => api("/api/voice/record", {}); $("vcCancel").onclick = () => api("/api/voice/cancel", {});
$("vcClear").onclick = () => { if (confirm("Delete your saved voiceprint?")) api("/api/voice/clear", {}); };
$("vcLock").onclick = () => api("/api/voice/lock", { on: !(S && S.voice.active) });
$("ttsTest").onclick = () => api("/api/tts_test", {});
$("helpClose").onclick = () => { $("helpModal").classList.remove("open"); syncModal(); }; $("helpBtn").onclick = () => openHelp();
$("aiClose").onclick = closeAi; $("aiModal").addEventListener("mousedown", (e) => { if (e.target.id === "aiModal") closeAi(); });
$("akSave").onclick = async () => {
  const key = $("akKey").value.trim(); if (!key) return note("Paste a key first.", "err");
  const slot = $("akSlot").value; const r = await api("/api/key", { provider: $("akProv").value.trim(), url: $("akUrl").value.trim(), model: $("akModel").value.trim(), slot: slot === "" ? null : slot === "new" ? "new" : Number(slot), key }).catch(() => null);
  if (r) { note(r.message, r.ok ? "ok" : "err"); if (r.ok) $("akKey").value = ""; } else note("That didn't work.", "err");
};
const KEYS = {
  mic: () => api("/api/mic", {}), stop: () => api("/api/stop", {}), capsule: () => api("/api/capsule", { on: !(S && S.capsule) }),
  ai: openAi, voice: openVoice, camera: showCamera, clear: () => api("/api/clear", {}), quit: () => { if (confirm("Close JARVIS?")) api("/api/quit", {}).finally(() => setTimeout(() => window.close(), 400)); },
};
document.querySelectorAll(".key").forEach((b) => (b.onclick = () => KEYS[b.dataset.k]()));
addEventListener("keydown", (e) => {
  const map = { F1: "mic", F2: "stop", F3: "capsule", F4: "ai", F5: "clear", F6: "voice", F7: "camera", F10: "quit" };
  if (map[e.key]) { e.preventDefault(); KEYS[map[e.key]](); }
  else if (e.key === "Escape") { closeAi(); closeVoice(); closeCamera(); $("helpModal").classList.remove("open"); syncModal(); }
  else if (e.key === "?" && document.activeElement !== $("cmd")) openHelp();
  else if (!e.ctrlKey && !e.metaKey && !e.altKey && e.key.length === 1 && document.activeElement === document.body) $("cmd").focus();
});

poll(); requestAnimationFrame(loop);

/* dot-matrix theme: same dots as the app icon */
const DOTS=[[-0.236,-1.0,0.0209],[-0.173,-1.0,0.0275],[-0.05,-0.998,0.0108],[0.012,-0.999,0.02],[0.072,-1.0,0.0275],[0.134,-1.0,0.0282],[0.257,-0.999,0.006],[-0.11,-0.997,0.0169],[0.197,-0.997,0.0161],[-0.418,-0.937,0.0084],[-0.357,-0.937,0.0161],[-0.296,-0.937,0.0275],[-0.233,-0.937,0.0334],[-0.173,-0.937,0.0255],[-0.11,-0.937,0.0149],[-0.049,-0.937,0.0149],[0.012,-0.937,0.0294],[0.073,-0.937,0.0317],[0.134,-0.937,0.0253],[0.197,-0.937,0.0169],[0.257,-0.937,0.0119],[0.318,-0.937,0.0149],[0.379,-0.937,0.0108],[-0.54,-0.878,0.0067],[-0.481,-0.878,0.0108],[-0.418,-0.876,0.0149],[-0.357,-0.878,0.0255],[-0.296,-0.878,0.034],[-0.233,-0.878,0.0307],[-0.172,-0.876,0.0169],[-0.11,-0.876,0.0108],[-0.051,-0.878,0.0227],[0.074,-0.877,0.0267],[0.196,-0.876,0.0108],[0.257,-0.878,0.0169],[0.319,-0.878,0.0239],[0.381,-0.878,0.0239],[0.442,-0.878,0.0217],[0.503,-0.876,0.0108],[0.012,-0.875,0.0323],[0.134,-0.875,0.0169],[-0.603,-0.813,0.0084],[-0.542,-0.815,0.0149],[-0.481,-0.815,0.0189],[-0.418,-0.815,0.0275],[-0.355,-0.815,0.0348],[-0.296,-0.815,0.0323],[-0.233,-0.815,0.0215],[-0.173,-0.815,0.0119],[-0.11,-0.815,0.0182],[-0.051,-0.815,0.0317],[0.012,-0.815,0.0322],[0.075,-0.815,0.02],[0.134,-0.815,0.0119],[0.197,-0.815,0.0169],[0.257,-0.815,0.0253],[0.319,-0.815,0.0267],[0.382,-0.815,0.0239],[0.442,-0.815,0.0227],[0.503,-0.815,0.02],[0.564,-0.815,0.0174],[0.627,-0.815,0.0042],[-0.663,-0.755,0.0161],[-0.603,-0.754,0.0227],[-0.54,-0.755,0.0253],[-0.481,-0.755,0.0317],[-0.418,-0.754,0.034],[-0.355,-0.754,0.0312],[-0.296,-0.755,0.0227],[-0.234,-0.753,0.0108],[-0.172,-0.754,0.0149],[-0.11,-0.755,0.0267],[0.012,-0.754,0.0233],[0.074,-0.753,0.0119],[0.196,-0.754,0.0241],[0.257,-0.755,0.0267],[0.319,-0.754,0.0233],[0.379,-0.754,0.02],[0.442,-0.755,0.0191],[0.501,-0.755,0.0191],[0.564,-0.755,0.0189],[0.627,-0.755,0.0179],[0.687,-0.755,0.0042],[-0.049,-0.752,0.0317],[0.134,-0.752,0.0149],[0.748,-0.694,0.0042],[-0.725,-0.693,0.0215],[-0.663,-0.693,0.0323],[-0.603,-0.693,0.0348],[-0.54,-0.693,0.034],[-0.481,-0.693,0.033],[-0.418,-0.693,0.0275],[-0.358,-0.693,0.0189],[-0.296,-0.693,0.0133],[-0.234,-0.693,0.0149],[-0.173,-0.693,0.0246],[-0.11,-0.693,0.0334],[-0.049,-0.693,0.0267],[0.012,-0.693,0.0149],[0.073,-0.693,0.0119],[0.134,-0.693,0.0215],[0.196,-0.693,0.0275],[0.257,-0.693,0.0253],[0.318,-0.693,0.0189],[0.379,-0.693,0.0152],[0.442,-0.693,0.0191],[0.503,-0.693,0.0189],[0.564,-0.693,0.0189],[0.624,-0.693,0.0169],[0.687,-0.693,0.0169],[-0.788,-0.631,0.0209],[-0.725,-0.631,0.0317],[-0.666,-0.633,0.0282],[-0.603,-0.631,0.0257],[-0.54,-0.631,0.0239],[-0.481,-0.631,0.0169],[-0.418,-0.631,0.0119],[-0.358,-0.631,0.0119],[-0.296,-0.631,0.0161],[-0.233,-0.633,0.0253],[-0.173,-0.633,0.0334],[-0.11,-0.631,0.0294],[0.075,-0.633,0.0191],[0.134,-0.633,0.0294],[0.196,-0.631,0.0253],[0.257,-0.633,0.0189],[0.38,-0.631,0.0174],[0.442,-0.631,0.0189],[0.501,-0.631,0.0182],[0.564,-0.631,0.0174],[0.626,-0.631,0.0169],[0.687,-0.631,0.0161],[0.748,-0.631,0.0149],[-0.051,-0.63,0.0174],[0.012,-0.63,0.0119],[0.072,-0.63,0.0191],[0.318,-0.63,0.0127],[-0.848,-0.57,0.006],[-0.788,-0.57,0.0149],[-0.725,-0.57,0.0133],[-0.664,-0.57,0.0108],[-0.603,-0.57,0.0119],[-0.543,-0.57,0.0119],[-0.481,-0.57,0.0149],[-0.418,-0.57,0.0182],[-0.358,-0.57,0.0233],[-0.296,-0.57,0.0304],[-0.233,-0.57,0.0334],[-0.173,-0.57,0.0294],[-0.11,-0.57,0.0174],[-0.049,-0.57,0.0108],[0.012,-0.57,0.02],[0.075,-0.57,0.0269],[0.134,-0.57,0.0275],[0.196,-0.57,0.0189],[0.257,-0.57,0.0123],[0.319,-0.57,0.0169],[0.379,-0.57,0.02],[0.442,-0.57,0.0189],[0.501,-0.57,0.0182],[0.564,-0.57,0.0179],[0.625,-0.57,0.0161],[0.687,-0.57,0.0169],[0.748,-0.57,0.0149],[0.809,-0.57,0.0149],[-0.849,-0.509,0.0108],[-0.788,-0.509,0.0149],[-0.666,-0.51,0.0215],[-0.603,-0.51,0.0241],[-0.542,-0.51,0.0241],[-0.481,-0.51,0.0282],[-0.356,-0.509,0.0323],[-0.296,-0.51,0.0322],[-0.233,-0.509,0.0241],[-0.173,-0.51,0.0161],[-0.11,-0.509,0.0119],[-0.051,-0.51,0.02],[0.012,-0.51,0.0283],[0.134,-0.51,0.0209],[0.195,-0.509,0.0119],[0.257,-0.51,0.0169],[0.318,-0.509,0.02],[0.379,-0.51,0.02],[0.442,-0.51,0.0179],[0.502,-0.509,0.0169],[0.564,-0.51,0.0169],[0.624,-0.51,0.0161],[0.687,-0.51,0.0161],[0.748,-0.509,0.0149],[0.809,-0.51,0.0149],[-0.725,-0.507,0.0174],[-0.418,-0.507,0.0322],[0.072,-0.507,0.0275],[0.872,-0.507,0.0067],[-0.91,-0.446,0.0084],[-0.851,-0.448,0.0215],[-0.788,-0.448,0.0299],[-0.725,-0.448,0.0338],[-0.664,-0.448,0.0334],[-0.603,-0.448,0.0338],[-0.54,-0.448,0.0334],[-0.481,-0.448,0.0323],[-0.418,-0.448,0.0294],[-0.357,-0.448,0.0239],[-0.296,-0.448,0.0182],[-0.233,-0.448,0.0123],[-0.173,-0.448,0.0149],[-0.11,-0.448,0.0211],[-0.051,-0.448,0.0299],[0.012,-0.448,0.0299],[0.072,-0.448,0.0209],[0.134,-0.448,0.0133],[0.197,-0.448,0.0174],[0.257,-0.448,0.0211],[0.318,-0.448,0.02],[0.379,-0.448,0.0189],[0.442,-0.448,0.0189],[0.501,-0.448,0.0174],[0.564,-0.448,0.0174],[0.625,-0.448,0.0161],[0.687,-0.448,0.0161],[0.748,-0.448,0.0149],[0.809,-0.448,0.0149],[0.871,-0.447,0.0123],[-0.788,-0.387,0.0317],[0.748,-0.386,0.0133],[-0.91,-0.385,0.0215],[-0.848,-0.385,0.0334],[-0.725,-0.385,0.0267],[-0.664,-0.385,0.0209],[-0.603,-0.385,0.0191],[-0.542,-0.385,0.0149],[-0.481,-0.385,0.0123],[-0.418,-0.385,0.0119],[-0.358,-0.385,0.0119],[-0.296,-0.385,0.0149],[-0.233,-0.385,0.0191],[-0.173,-0.385,0.0253],[-0.11,-0.385,0.0299],[-0.051,-0.385,0.0275],[0.012,-0.385,0.0209],[0.072,-0.385,0.0123],[0.134,-0.385,0.0169],[0.197,-0.385,0.0209],[0.257,-0.385,0.02],[0.316,-0.385,0.0189],[0.381,-0.385,0.0174],[0.442,-0.385,0.0174],[0.501,-0.385,0.0169],[0.564,-0.385,0.0161],[0.624,-0.385,0.0152],[0.687,-0.385,0.0161],[0.809,-0.385,0.0149],[0.87,-0.385,0.0123],[0.93,-0.385,0.0084],[-0.91,-0.325,0.033],[-0.851,-0.325,0.0317],[-0.788,-0.325,0.0191],[-0.725,-0.325,0.0149],[-0.665,-0.324,0.0108],[-0.603,-0.324,0.0133],[-0.542,-0.324,0.0149],[-0.481,-0.325,0.02],[-0.418,-0.325,0.0227],[-0.358,-0.325,0.0239],[-0.296,-0.325,0.0282],[-0.233,-0.325,0.0307],[-0.173,-0.325,0.0304],[-0.11,-0.325,0.0255],[-0.051,-0.325,0.0189],[0.012,-0.325,0.0123],[0.073,-0.325,0.0169],[0.134,-0.325,0.0227],[0.197,-0.325,0.0211],[0.257,-0.325,0.02],[0.319,-0.325,0.0179],[0.379,-0.325,0.0174],[0.442,-0.325,0.0174],[0.503,-0.325,0.0161],[0.564,-0.325,0.0161],[0.625,-0.325,0.0149],[0.687,-0.325,0.0149],[0.746,-0.325,0.0133],[0.809,-0.325,0.0127],[0.872,-0.325,0.0123],[0.931,-0.325,0.0108],[0.073,-0.264,0.0211],[0.196,-0.264,0.0189],[0.442,-0.264,0.0169],[0.501,-0.264,0.0161],[0.624,-0.264,0.0149],[0.687,-0.264,0.0149],[0.748,-0.265,0.0127],[0.931,-0.264,0.0108],[-0.972,-0.263,0.0174],[-0.91,-0.263,0.0304],[-0.848,-0.263,0.0174],[-0.788,-0.263,0.0119],[-0.725,-0.263,0.0174],[-0.664,-0.263,0.0233],[-0.603,-0.263,0.0283],[-0.54,-0.263,0.0317],[-0.481,-0.263,0.0334],[-0.418,-0.263,0.0322],[-0.355,-0.263,0.0307],[-0.296,-0.263,0.0294],[-0.233,-0.263,0.0246],[-0.173,-0.263,0.0189],[-0.11,-0.263,0.0149],[-0.051,-0.263,0.0149],[0.012,-0.263,0.02],[0.134,-0.263,0.0227],[0.257,-0.263,0.0189],[0.319,-0.263,0.0182],[0.379,-0.263,0.0169],[0.564,-0.263,0.0161],[0.809,-0.263,0.0133],[0.87,-0.263,0.0119],[0.99,-0.263,0.0042],[-0.97,-0.203,0.0227],[-0.91,-0.203,0.0152],[-0.849,-0.201,0.0108],[-0.788,-0.203,0.0227],[-0.725,-0.203,0.0299],[-0.664,-0.203,0.0317],[-0.603,-0.203,0.0307],[-0.541,-0.202,0.0253],[-0.481,-0.201,0.0215],[-0.418,-0.203,0.02],[-0.357,-0.201,0.0149],[-0.296,-0.201,0.0133],[-0.173,-0.201,0.0133],[-0.11,-0.203,0.0182],[-0.049,-0.201,0.0209],[0.012,-0.203,0.0227],[0.072,-0.203,0.0211],[0.134,-0.201,0.02],[0.197,-0.203,0.0189],[0.257,-0.203,0.0179],[0.319,-0.203,0.0174],[0.381,-0.201,0.0161],[0.442,-0.203,0.0161],[0.502,-0.202,0.0149],[0.564,-0.201,0.0149],[0.624,-0.203,0.0133],[0.687,-0.203,0.0149],[0.748,-0.201,0.0123],[0.809,-0.203,0.0123],[0.869,-0.203,0.0119],[0.931,-0.201,0.0108],[0.991,-0.203,0.0084],[-0.233,-0.2,0.0123],[0.992,-0.141,0.0084],[-0.972,-0.14,0.0149],[-0.91,-0.14,0.0149],[-0.848,-0.14,0.0239],[-0.788,-0.14,0.0317],[-0.725,-0.14,0.0317],[-0.664,-0.14,0.0239],[-0.603,-0.14,0.0189],[-0.54,-0.14,0.0149],[-0.481,-0.14,0.0133],[-0.418,-0.14,0.0149],[-0.357,-0.14,0.0149],[-0.296,-0.14,0.0209],[-0.233,-0.14,0.0233],[-0.173,-0.14,0.0233],[-0.11,-0.14,0.0241],[-0.051,-0.14,0.0227],[0.012,-0.14,0.0227],[0.073,-0.14,0.02],[0.134,-0.14,0.02],[0.196,-0.14,0.0174],[0.257,-0.14,0.0179],[0.319,-0.14,0.0169],[0.379,-0.14,0.0169],[0.442,-0.14,0.0161],[0.501,-0.14,0.0149],[0.564,-0.14,0.0149],[0.625,-0.14,0.0133],[0.687,-0.14,0.0133],[0.748,-0.14,0.0119],[0.809,-0.14,0.0127],[0.87,-0.14,0.0108],[0.931,-0.14,0.0108],[-0.973,-0.081,0.0119],[-0.91,-0.081,0.0239],[-0.848,-0.081,0.0322],[-0.788,-0.081,0.0282],[-0.664,-0.079,0.0119],[-0.603,-0.079,0.0123],[-0.542,-0.079,0.0169],[-0.481,-0.079,0.0227],[-0.418,-0.081,0.0246],[-0.357,-0.081,0.0241],[-0.296,-0.081,0.0253],[-0.233,-0.081,0.0246],[-0.173,-0.081,0.0233],[-0.11,-0.081,0.0227],[-0.049,-0.081,0.0209],[0.012,-0.081,0.02],[0.072,-0.081,0.02],[0.134,-0.081,0.0189],[0.197,-0.081,0.0189],[0.257,-0.081,0.0174],[0.318,-0.081,0.0169],[0.379,-0.081,0.0161],[0.442,-0.081,0.0161],[0.503,-0.081,0.0149],[0.564,-0.081,0.0149],[0.625,-0.081,0.0133],[0.687,-0.081,0.0133],[0.748,-0.081,0.0119],[0.809,-0.081,0.0119],[0.87,-0.081,0.0108],[0.931,-0.081,0.0094],[0.991,-0.081,0.009],[-0.725,-0.078,0.02],[-0.602,-0.019,0.0227],[-0.481,-0.019,0.0253],[-0.355,-0.021,0.0233],[-0.296,-0.019,0.0233],[-0.051,-0.019,0.0189],[-0.973,-0.018,0.0191],[-0.91,-0.018,0.0323],[-0.848,-0.018,0.0299],[-0.788,-0.018,0.0189],[-0.727,-0.018,0.0108],[-0.666,-0.018,0.0149],[-0.543,-0.018,0.0253],[-0.418,-0.018,0.0246],[-0.358,-0.018,0.0233],[-0.233,-0.018,0.0227],[-0.173,-0.018,0.0215],[-0.11,-0.018,0.02],[0.012,-0.018,0.02],[0.072,-0.018,0.0189],[0.134,-0.018,0.0182],[0.197,-0.018,0.0169],[0.257,-0.018,0.0174],[0.319,-0.018,0.0161],[0.379,-0.018,0.0161],[0.442,-0.018,0.0149],[0.501,-0.018,0.0149],[0.564,-0.018,0.0149],[0.624,-0.018,0.0123],[0.687,-0.018,0.0133],[0.748,-0.018,0.0108],[0.809,-0.018,0.0119],[0.869,-0.018,0.0108],[0.931,-0.018,0.0094],[0.991,-0.018,0.0084],[-0.973,0.042,0.0283],[-0.91,0.042,0.0317],[-0.848,0.042,0.02],[-0.787,0.043,0.0108],[-0.725,0.043,0.0169],[-0.665,0.043,0.0253],[-0.603,0.042,0.027],[-0.542,0.042,0.0253],[-0.481,0.042,0.0253],[-0.418,0.042,0.0241],[-0.356,0.043,0.0227],[-0.296,0.042,0.0227],[-0.233,0.042,0.0217],[-0.173,0.042,0.0209],[-0.11,0.042,0.02],[-0.051,0.042,0.0189],[0.012,0.042,0.0189],[0.072,0.042,0.0174],[0.134,0.042,0.0174],[0.197,0.042,0.0169],[0.257,0.042,0.0161],[0.318,0.042,0.0149],[0.379,0.042,0.0152],[0.442,0.042,0.0149],[0.501,0.042,0.0133],[0.564,0.042,0.0123],[0.625,0.042,0.0119],[0.686,0.043,0.0108],[0.746,0.042,0.0108],[0.809,0.042,0.0108],[0.869,0.042,0.0094],[0.931,0.043,0.0084],[0.991,0.043,0.0084],[-0.355,0.101,0.0215],[-0.97,0.104,0.0282],[-0.91,0.104,0.0215],[-0.849,0.104,0.0108],[-0.788,0.104,0.0179],[-0.725,0.104,0.0267],[-0.666,0.104,0.0267],[-0.603,0.104,0.0253],[-0.54,0.104,0.0239],[-0.481,0.104,0.0233],[-0.418,0.104,0.0233],[-0.358,0.104,0.0215],[-0.296,0.104,0.0215],[-0.233,0.104,0.0211],[-0.173,0.104,0.0209],[-0.11,0.104,0.0191],[-0.051,0.104,0.0189],[0.012,0.104,0.0189],[0.072,0.104,0.0169],[0.134,0.104,0.0179],[0.197,0.104,0.0169],[0.257,0.104,0.0169],[0.318,0.104,0.0149],[0.379,0.104,0.0152],[0.442,0.104,0.0149],[0.501,0.104,0.0149],[0.564,0.104,0.0127],[0.625,0.104,0.0119],[0.687,0.104,0.0119],[0.746,0.104,0.0108],[0.809,0.104,0.0094],[0.869,0.104,0.009],[0.93,0.104,0.0084],[0.991,0.104,0.0084],[-0.972,0.164,0.0189],[-0.91,0.164,0.0133],[-0.848,0.164,0.0149],[-0.788,0.164,0.0267],[-0.727,0.164,0.0267],[-0.666,0.164,0.0255],[-0.603,0.164,0.0253],[-0.54,0.164,0.0233],[-0.481,0.164,0.0227],[-0.418,0.164,0.0227],[-0.357,0.164,0.0211],[-0.296,0.164,0.0211],[-0.233,0.164,0.02],[-0.173,0.164,0.02],[-0.11,0.164,0.0189],[-0.051,0.164,0.0179],[0.012,0.164,0.0174],[0.072,0.166,0.0161],[0.134,0.164,0.0161],[0.196,0.166,0.0149],[0.257,0.166,0.0149],[0.318,0.164,0.0149],[0.379,0.164,0.0149],[0.442,0.164,0.0127],[0.501,0.164,0.0123],[0.564,0.164,0.0119],[0.624,0.164,0.0108],[0.687,0.166,0.0108],[0.746,0.164,0.0094],[0.809,0.164,0.0094],[0.869,0.166,0.0084],[0.931,0.164,0.0084],[0.99,0.164,0.0067],[-0.973,0.227,0.0127],[-0.91,0.227,0.0127],[-0.848,0.227,0.0239],[-0.788,0.227,0.0275],[-0.725,0.227,0.0267],[-0.666,0.227,0.0241],[-0.603,0.227,0.0241],[-0.54,0.227,0.0233],[-0.481,0.227,0.0215],[-0.418,0.227,0.0217],[-0.357,0.227,0.0211],[-0.296,0.227,0.0209],[-0.233,0.227,0.02],[-0.173,0.227,0.0189],[-0.11,0.227,0.0182],[-0.051,0.227,0.0174],[0.012,0.227,0.0174],[0.072,0.227,0.0169],[0.134,0.227,0.0169],[0.196,0.227,0.0149],[0.257,0.227,0.0152],[0.319,0.227,0.0149],[0.379,0.227,0.0149],[0.442,0.227,0.0133],[0.501,0.227,0.0127],[0.564,0.227,0.0119],[0.625,0.227,0.0108],[0.687,0.227,0.0108],[0.746,0.227,0.009],[0.809,0.227,0.0094],[0.87,0.227,0.0084],[0.931,0.227,0.0084],[0.99,0.227,0.0067],[-0.973,0.287,0.0042],[-0.911,0.289,0.0149],[-0.85,0.288,0.0267],[-0.788,0.287,0.0267],[-0.725,0.287,0.0253],[-0.665,0.289,0.0233],[-0.603,0.288,0.0227],[-0.48,0.289,0.0211],[-0.418,0.288,0.0209],[-0.355,0.287,0.02],[-0.296,0.287,0.0191],[-0.234,0.289,0.0189],[-0.173,0.287,0.0182],[-0.11,0.288,0.0169],[-0.051,0.288,0.0169],[0.012,0.288,0.0161],[0.072,0.287,0.0152],[0.134,0.288,0.0149],[0.196,0.287,0.0149],[0.257,0.287,0.0149],[0.318,0.287,0.0127],[0.379,0.287,0.0133],[0.442,0.288,0.0119],[0.501,0.287,0.0119],[0.564,0.287,0.0108],[0.624,0.287,0.0108],[0.687,0.287,0.0108],[0.746,0.288,0.0084],[0.807,0.287,0.0084],[0.869,0.287,0.0084],[0.931,0.287,0.0067],[-0.54,0.29,0.0227],[-0.358,0.29,0.02],[-0.91,0.349,0.0191],[-0.851,0.349,0.0275],[-0.788,0.349,0.0257],[-0.725,0.349,0.0233],[-0.664,0.349,0.0227],[-0.603,0.349,0.0227],[-0.54,0.349,0.0215],[-0.481,0.349,0.0209],[-0.418,0.349,0.0211],[-0.358,0.349,0.02],[-0.296,0.349,0.0189],[-0.233,0.349,0.0189],[-0.173,0.349,0.0182],[-0.11,0.349,0.0174],[-0.051,0.349,0.0169],[0.012,0.349,0.0169],[0.072,0.349,0.0161],[0.134,0.349,0.0149],[0.194,0.349,0.0149],[0.257,0.349,0.0149],[0.319,0.349,0.0133],[0.379,0.349,0.0127],[0.442,0.349,0.0123],[0.501,0.349,0.0119],[0.564,0.349,0.0108],[0.624,0.349,0.0108],[0.687,0.349,0.0108],[0.746,0.349,0.009],[0.809,0.349,0.009],[0.869,0.349,0.0084],[0.931,0.349,0.0084],[-0.851,0.409,0.0255],[-0.788,0.41,0.0241],[-0.725,0.41,0.0233],[-0.666,0.409,0.0227],[-0.603,0.41,0.0211],[-0.542,0.41,0.0211],[-0.481,0.409,0.0209],[-0.418,0.41,0.02],[-0.358,0.409,0.02],[-0.296,0.409,0.0189],[-0.233,0.41,0.0189],[-0.173,0.41,0.0174],[-0.11,0.41,0.0174],[-0.051,0.41,0.0169],[0.073,0.41,0.0149],[0.134,0.41,0.0149],[0.257,0.41,0.0127],[0.442,0.41,0.0119],[0.501,0.41,0.0108],[0.564,0.41,0.0094],[0.624,0.41,0.0094],[0.687,0.41,0.009],[0.746,0.41,0.0084],[0.809,0.41,0.0084],[0.869,0.41,0.0067],[0.93,0.41,0.006],[-0.91,0.412,0.0133],[0.012,0.412,0.0161],[0.197,0.412,0.0133],[0.318,0.412,0.0123],[0.379,0.412,0.0123],[-0.849,0.472,0.0227],[-0.788,0.472,0.0239],[-0.725,0.472,0.0239],[-0.663,0.472,0.0217],[-0.603,0.472,0.0215],[-0.542,0.472,0.0209],[-0.481,0.472,0.0209],[-0.418,0.472,0.0209],[-0.357,0.472,0.0189],[-0.296,0.472,0.0189],[-0.234,0.472,0.0174],[-0.173,0.472,0.0182],[-0.11,0.472,0.0174],[-0.051,0.472,0.0169],[0.012,0.472,0.0169],[0.073,0.472,0.0149],[0.134,0.472,0.0149],[0.196,0.472,0.0133],[0.257,0.472,0.0133],[0.318,0.472,0.0119],[0.379,0.472,0.0123],[0.442,0.472,0.0119],[0.501,0.472,0.0108],[0.564,0.472,0.0108],[0.624,0.472,0.0094],[0.687,0.472,0.009],[0.746,0.472,0.0084],[0.809,0.472,0.0084],[0.869,0.472,0.0084],[-0.664,0.533,0.0211],[-0.603,0.533,0.0209],[-0.481,0.533,0.0191],[-0.418,0.533,0.0189],[-0.296,0.533,0.0169],[-0.233,0.533,0.0169],[0.625,0.533,0.0084],[0.746,0.533,0.0067],[0.809,0.531,0.0067],[-0.848,0.534,0.009],[-0.788,0.534,0.0233],[-0.725,0.534,0.0227],[-0.54,0.534,0.02],[-0.355,0.534,0.0182],[-0.173,0.534,0.0169],[-0.11,0.534,0.0161],[-0.051,0.534,0.0161],[0.012,0.534,0.0161],[0.072,0.534,0.0149],[0.134,0.534,0.0149],[0.194,0.534,0.0127],[0.257,0.534,0.0133],[0.319,0.534,0.0119],[0.379,0.534,0.0119],[0.442,0.534,0.0119],[0.501,0.534,0.0108],[0.564,0.534,0.009],[0.687,0.534,0.0084],[-0.788,0.593,0.0169],[0.012,0.593,0.0149],[0.625,0.593,0.0084],[-0.727,0.594,0.0227],[-0.663,0.594,0.0211],[-0.603,0.594,0.0211],[-0.54,0.594,0.0209],[-0.481,0.594,0.02],[-0.418,0.594,0.02],[-0.358,0.594,0.0189],[-0.296,0.594,0.0182],[-0.233,0.594,0.0174],[-0.173,0.594,0.0174],[-0.11,0.594,0.0169],[-0.051,0.594,0.0161],[0.072,0.594,0.0149],[0.134,0.594,0.0149],[0.196,0.594,0.0123],[0.257,0.594,0.0127],[0.318,0.594,0.0119],[0.379,0.594,0.0119],[0.442,0.594,0.0108],[0.501,0.594,0.0108],[0.564,0.594,0.009],[0.687,0.594,0.0084],[0.746,0.594,0.0084],[0.807,0.594,0.006],[-0.785,0.654,0.0042],[-0.725,0.655,0.0179],[-0.541,0.656,0.0182],[-0.418,0.655,0.0174],[-0.173,0.655,0.0161],[-0.112,0.655,0.0149],[-0.051,0.655,0.0149],[0.072,0.655,0.0133],[0.257,0.655,0.0119],[0.318,0.655,0.0108],[0.379,0.655,0.0108],[0.564,0.655,0.0084],[0.624,0.654,0.0084],[0.687,0.654,0.0084],[0.746,0.655,0.006],[-0.666,0.657,0.0209],[-0.603,0.657,0.0191],[-0.481,0.657,0.0189],[-0.358,0.657,0.0174],[-0.296,0.657,0.0169],[-0.233,0.657,0.0161],[0.012,0.657,0.0149],[0.134,0.657,0.0127],[0.194,0.657,0.0123],[0.442,0.657,0.0108],[0.501,0.657,0.0094],[0.685,0.715,0.006],[-0.725,0.716,0.0042],[-0.666,0.716,0.02],[-0.603,0.716,0.02],[-0.54,0.716,0.0189],[-0.481,0.716,0.0189],[-0.418,0.716,0.0182],[-0.358,0.716,0.0169],[-0.296,0.716,0.0169],[-0.233,0.716,0.0161],[-0.173,0.718,0.0149],[-0.11,0.716,0.0149],[-0.051,0.716,0.0149],[0.012,0.716,0.0149],[0.072,0.716,0.0133],[0.134,0.716,0.0127],[0.196,0.716,0.0119],[0.257,0.716,0.0123],[0.318,0.716,0.0108],[0.379,0.716,0.0108],[0.442,0.716,0.0094],[0.501,0.716,0.0094],[0.564,0.716,0.0084],[0.624,0.716,0.0084],[-0.603,0.776,0.0149],[-0.481,0.776,0.0174],[-0.416,0.778,0.0161],[-0.357,0.776,0.0161],[-0.294,0.778,0.0149],[-0.234,0.778,0.0149],[-0.172,0.777,0.0149],[-0.11,0.778,0.0133],[-0.051,0.778,0.0133],[0.072,0.776,0.0123],[0.134,0.778,0.0119],[0.196,0.778,0.0108],[0.257,0.776,0.0119],[0.316,0.778,0.0108],[0.379,0.776,0.0094],[0.442,0.778,0.0094],[0.501,0.778,0.0084],[0.563,0.778,0.0067],[0.626,0.777,0.006],[-0.54,0.779,0.0179],[0.012,0.779,0.0133],[-0.542,0.839,0.0119],[-0.481,0.839,0.0174],[-0.416,0.839,0.0161],[-0.357,0.839,0.0161],[-0.296,0.839,0.0161],[-0.234,0.839,0.0149],[-0.173,0.839,0.0149],[-0.11,0.839,0.0149],[-0.051,0.839,0.0149],[0.012,0.839,0.0133],[0.072,0.839,0.0127],[0.134,0.839,0.0127],[0.194,0.839,0.0119],[0.257,0.839,0.0119],[0.318,0.839,0.009],[0.379,0.839,0.0108],[0.44,0.839,0.0084],[0.501,0.839,0.0084],[0.564,0.839,0.0067],[-0.418,0.899,0.0127],[-0.358,0.9,0.0149],[-0.296,0.9,0.0149],[-0.233,0.9,0.0149],[-0.173,0.899,0.0133],[-0.11,0.899,0.0127],[-0.051,0.9,0.0123],[0.012,0.9,0.0119],[0.073,0.9,0.0108],[0.318,0.9,0.0084],[0.379,0.9,0.0084],[-0.478,0.901,0.0042],[0.134,0.901,0.0119],[0.197,0.901,0.0108],[0.257,0.901,0.0094],[0.44,0.901,0.006],[0.501,0.901,0.0042],[-0.296,0.961,0.0094],[-0.233,0.961,0.0133],[-0.173,0.961,0.0149],[-0.11,0.961,0.0127],[-0.051,0.961,0.0127],[0.012,0.961,0.0123],[0.072,0.961,0.0119],[0.134,0.961,0.0108],[0.196,0.961,0.009],[0.257,0.961,0.0094],[0.319,0.961,0.0084],[-0.11,1.021,0.0067],[-0.051,1.021,0.0084],[0.01,1.021,0.0084],[0.072,1.021,0.0084],[0.134,1.021,0.0084],[0.194,1.021,0.006]];
function dotBall(g,x,y,R,t,e,spin,ink,form=1){g.fillStyle=ink;g.beginPath();
 for(const[u,v,s]of DOTS){const q=Math.hypot(u,v),w=Math.sin(q*11-t/130)*e,k=1+w*.06,away=(1-form)*(1.5+Math.sin(u*40+v*17));
  const a=Math.atan2(v,u)+(1-form)*2,px=x+Math.cos(a)*q*R*(k+away),py=y+Math.sin(a)*q*R*(k+away),r=Math.max(.4,s*R*(1+w*.45+.12*Math.sin(u*3+v*2-spin*2)));
  g.moveTo(px+r,py);g.arc(px,py,r,0,7)}g.fill()}

const DB={e:0,spin:0};
frameOrb=function(now,dt){const st=S?S.state:"idle",lv=S?S.level:0;
 const goal=st==="speaking"?.35+Math.min(.65,lv*3):st==="listening"?.2+Math.min(.8,lv*4):st==="thinking"?.35:st==="confirming"?.2:0;
 DB.e+=(goal-DB.e)*ease(dt,goal>DB.e?16:5);DB.spin+=dt*(st==="thinking"?2.5:.5);
 cx2.setTransform(DPR,0,0,DPR,0,0);cx2.clearRect(0,0,W,H);
 const x=W/2,y=H*.46,R=Math.max(20,Math.min(W*.33,H*.31))*(1+DB.e*.05+Math.sin(now/900)*.01);
 dotBall(cx2,x,y,R,now,DB.e,DB.spin,"#F5F4F0");
 cx2.strokeStyle="#f5f4f033";cx2.setLineDash([3,7]);cx2.beginPath();cx2.ellipse(x,y,R*1.4,R*.3,-.12,0,TAU);cx2.stroke();cx2.setLineDash([]);
 const o=DB.spin*1.3,a=Math.cos(o)*R*1.4,b=Math.sin(o)*R*.3;cx2.fillStyle="#fff";cx2.beginPath();cx2.arc(x+a*.993+b*.12,y-a*.12+b*.993,4,0,TAU);cx2.fill()};
{const right=document.querySelector(".col.right"),status=document.querySelector(".col.left .panel");right.prepend(status);
 const b=document.createElement("button");b.className="railbtn";b.textContent="Details";b.setAttribute("aria-expanded","true");document.querySelector(".center").append(document.querySelector(".keys"));
 b.onclick=()=>{const off=document.querySelector(".hud").classList.toggle("norail");b.setAttribute("aria-expanded",String(!off))};document.querySelector(".mark").append(b)}

/* toolbar icons */
{const I={mic:'<rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5 11a7 7 0 0 0 14 0M12 18v3"/>',stop:'<rect x="6" y="6" width="12" height="12" rx="2"/>',
 capsule:'<rect x="3" y="8" width="18" height="8" rx="4"/>',ai:'<path d="M12 3l2 7 7 2-7 2-2 7-2-7-7-2 7-2z"/>',voice:'<path d="M4 10v4M8 6v12M12 3v18M16 7v10M20 10v4"/>',
 camera:'<path d="M8 13V5a1.5 1.5 0 0 1 3 0v6V4a1.5 1.5 0 0 1 3 0v7V6a1.5 1.5 0 0 1 3 0v8c0 4-2 7-6 7-3 0-4-2-7-7a1.5 1.5 0 0 1 2.500-1.500z"/>',
 clear:'<path d="M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13"/>',quit:'<path d="M12 3v9M7 6a8 8 0 1 0 10 0"/>'};
 document.querySelectorAll(".key").forEach((k)=>{k.insertAdjacentHTML("afterbegin",'<svg viewBox="0 0 24 24" aria-hidden="true">'+I[k.dataset.k]+'</svg>');if(k.dataset.k==="mic")k.querySelector("span").textContent="Talk"})}

/* ---------------- the assistant's chosen name (the window title stays JARVIS so the app can find itself) */
let shownName = "";
function wakePhrase() { return "Hey " + (!shownName || shownName === "JARVIS" ? "Jarvis" : shownName); }
function showName(n) {
  if (!n || n === shownName) return; shownName = n;
  for (const e of document.querySelectorAll(".mark span, .brand h1")) e.textContent = n;
  const wake = wakePhrase();
  for (const e of document.querySelectorAll("[data-wake]")) e.textContent = wake;
  $("cmd").placeholder = `Type a request, or say "${wake}"`;
}
$("anameSave").onclick = () => api("/api/name", { name: $("aname").value }).then((r) => { if (r.ok) $("aname").value = ""; });
$("aname").onkeydown = (e) => { e.stopPropagation(); if (e.key === "Enter") $("anameSave").click(); };

/* ---------------- command guide (/help) */
/* [icon, colour, title, text ({wake} and {name} are filled in), button] */
const GUIDE=[
["mic","#4cc9f0","Talk to it","Say \"{wake}\", tap Right Ctrl, or just type."],
["bolt","#ffd166","Ask it to do things","\"Open YouTube\", \"Set a timer for 5 minutes\", \"Turn the volume down\"."],
["key","#80ed99","Add your AI key","Get a free key at console.groq.com, then paste it here.","ai"],
["wave","#c77dff","Teach it your voice","Read five short sentences so it can obey only you.","voice"],
["tag","#ff8fab","Change its name","Type /name Friday. Then wake it with \"Hey Friday\".","voice"],
["phone","#ff9f68","Use it on your phone","Get our mobile app and scan the code to connect.","app"]];
const ICONS={
mic:'<rect x="9" y="3" width="6" height="11" rx="3"/><path class="i-pulse" d="M5 11a7 7 0 0 0 14 0M12 18v3"/>',
bolt:'<path class="i-pulse" d="M13 2 4 14h7l-1 8 9-12h-7z"/>',
key:'<g class="i-swing"><circle cx="8" cy="12" r="4"/><path d="M12 12h9M18 12v4M21 12v3"/></g>',
wave:'<path class="i-bar" d="M4 10v4"/><path class="i-bar" d="M8 6v12"/><path class="i-bar" d="M12 3v18"/><path class="i-bar" d="M16 7v10"/><path class="i-bar" d="M20 10v4"/>',
tag:'<g class="i-swing"><path d="M3 4h8l10 10-7 7L4 11z"/><circle cx="8" cy="9" r="1.4"/></g>',
phone:'<g class="i-float"><rect x="7" y="2" width="10" height="20" rx="2.500"/><path d="M11 18h2"/></g>'};
const HELP=[["AI and keys",[["/keys","Open AI Core to add, switch or remove keys"],["/key groq 2","Opens the same panel to manage that key"],["/delkey groq 2","Delete saved key number 2 for Groq"],["/provider groq 2","Choose which AI service and key JARVIS uses"],["/model NAME","Change the AI model, for speed or quality"]]],
["Voice",[["/stt offline|cloud|auto","Where your speech is turned into text"],["/interrupt on|off","Talk over JARVIS to stop it"],["/conversation","Keep listening for a back-and-forth chat"],["/followup","Listen for a follow-up after a reply"],["/idle SECONDS","How long it waits before ending a session"],["/pause SECONDS","Silence that means you have finished speaking"],["/voice","Voice lock, so it responds to your voice"]]],
["App and devices",[["/phone on|off","Allow or stop phone control"],["/capsule on|off","Show or hide the small floating capsule"],["/camera on|off","Hand gesture control through the camera"],["/light on|off","Lighter app for low-end laptops"],["/light on|off","Light mode for low-end PCs: fewer animations, less CPU"],["/perf auto|low|high","Balance smoothness against processor use"],["/name NAME","Rename your assistant"],["/signin","Sign in to Google in the JARVIS browser"],["/shortcut","Create the desktop shortcut again"],["/clear","Clear the activity log"]]]];
function openHelp(){if(document.getElementById("help"))return;const el=(t,c,x)=>{const e=document.createElement(t);if(c)e.className=c;if(x)e.textContent=x;return e};
 const fill=t=>t.replace("{wake}",wakePhrase()),before=document.activeElement;
 const wrap=el("div"),box=el("div","hbox"),head=el("header"),x=el("button","hx","Close"),body=el("div","hbody");wrap.id="help";box.setAttribute("role","dialog");box.setAttribute("aria-label","Help");
 const title=el("div");title.append(el("h2","","How can we help?"),el("p","","Six things to get you started."));head.append(title,x);
 const guide=el("div","hguide");
 GUIDE.forEach(([icon,color,h,t,go],i)=>{const c=el("article"),ic=el("i","hicon");c.style.setProperty("--c",color);c.style.animationDelay=i*60+"ms";
  ic.innerHTML='<svg viewBox="0 0 24 24" aria-hidden="true">'+ICONS[icon]+'</svg>';
  const txt=el("div");txt.append(el("h4","",h),el("p","",fill(t)));
  if(go){const a=el("button","hgo",{ai:"Add key",voice:"Open voice settings",app:"Get the app"}[go]);a.onclick=()=>{close();go==="ai"?openAi():go==="voice"?openVoice():window.showMobileApp?.()};txt.append(a)}
  c.append(ic,txt);guide.append(c)});
 body.append(guide);
 const more=(label)=>{const d=el("details","hmore");d.append(el("summary","",label));body.append(d);return d};
 const keys=more("Keyboard shortcuts");keys.append($("helpModal").querySelector(".keys-list").cloneNode(true));
 const all=more("All typed commands");
 for(const[name,rows]of HELP){all.append(el("h3","",name));for(const[c,d]of rows){const b=el("button","hrow");b.append(el("code","",c),el("span","",d));b.onclick=()=>{close();const i=$("cmd");i.value=c.replace(/ (NAME|SECONDS)$/," ").replace(/ \S*\|\S*$/," ");i.focus()};all.append(b)}}
 const tour=el("button","hgo","Take the tour");tour.onclick=()=>{close();window.startTour()};body.prepend(tour);
 box.append(head,body);wrap.append(box);document.body.append(wrap);
 const key=e=>{if(e.key==="Escape")close()};function close(){wrap.remove();removeEventListener("keydown",key);before?.focus?.()}
 x.onclick=close;wrap.onclick=e=>{if(e.target===wrap)close()};addEventListener("keydown",key);x.focus()}
/* fade the edges of the right column when there is more to scroll */
{const r=document.querySelector(".col.right");if(r){const upd=()=>{r.classList.toggle("more-up",r.scrollTop>4);r.classList.toggle("more-down",r.scrollHeight-r.clientHeight-r.scrollTop>4)};
r.addEventListener("scroll",upd,{passive:true});new ResizeObserver(upd).observe(r);setInterval(upd,1500)}}

/* ---------------- first-launch account: after the intro, before the pairing QR */
/* Keep the home screen out of sight from the first frame, until sign-up and pairing are finished. */
const homeParts=[...document.body.children].filter(e=>e.id!=="boot"&&e.tagName!=="SCRIPT");
homeParts.forEach(e=>e.classList.add("homewait"));document.body.classList.add("setup");
window.revealHome=()=>{if(!document.body.classList.contains("setup"))return;document.body.classList.remove("setup");homeParts.forEach(e=>{e.classList.remove("homewait");e.classList.add("homein")})};
window.jarvisAccount=new Promise(done=>{
 const boot=$("boot"),afterIntro=()=>new Promise(ok=>{const c=()=>boot.classList.contains("done")?ok():setTimeout(c,30);c()});
 const get=()=>api("/api/account",{}).catch(()=>new Promise(r=>setTimeout(r,800)).then(get));
 get().then(async r=>{if(r.account){window.setProfile(r.account);window.revealHome();return done()}await afterIntro();build(done)});
 function build(done){const w=document.createElement("div");w.id="acct";w.setAttribute("role","dialog");w.setAttribute("aria-label","Create your account");
 w.innerHTML=`<div class="abox"><aside><img src="/icon.png" alt=""><h2>Welcome to JARVIS</h2><p>Create your profile to get started. It stays on this PC.</p><ol><li class="on">Your profile</li><li>Terms and privacy</li></ol></aside><main>
 <section id="a1"><h3>Create your account</h3><div class="aface"><label class="aphoto"><span id="apic">+</span><span><b>Profile picture</b><small>Upload, or pick a face</small></span><input id="afile" type="file" accept="image/*" hidden></label><div id="afaces"></div></div>
 <div class="agrid"><label>Full name<input id="aname" maxlength="60" autocomplete="name"></label><label>What should JARVIS call you?<input id="anick" maxlength="30"></label><label>Email (optional)<input id="amail" type="email" maxlength="100" autocomplete="email"></label><label>Occupation (optional)<input id="arole" maxlength="60"></label></div></section>
 <section id="a2" hidden><h3>Terms and privacy</h3><div class="apol">
 <h4>Your data on this PC</h4><p>Your profile, picture, settings, API keys and paired devices are stored on this computer. JARVIS has no advertising or analytics.</p>
 <h4>Online services</h4><p>To understand requests, your commands, recorded speech and screenshots you ask about may be sent to the AI provider whose key you add, and handled under its privacy policy.</p>
 <h4>Phone connection</h4><p>Paired phones can send commands and files and may share status, battery and location. If you set up a relay, that traffic passes through it. A local connection is not encrypted, so use a network you trust.</p>
 <h4>Control of your computer</h4><p>JARVIS can open apps, type, move the mouse and manage files. Check important commands, and accept only devices you know.</p>
 <h4>API keys and availability</h4><p>You supply your own key. Features depend on your key, plan and provider, and may stop working. Provider charges are your responsibility.</p>
 <h4>Your choices</h4><p>You can remove paired devices and keys at any time. To delete your profile, close JARVIS and delete account.json from the JARVIS data folder.</p>
 <h4>Terms of use</h4><p>JARVIS is a personal project designed by Arjun and is provided as is, without warranty. Use it only on computers and devices you have permission to control.</p></div>
 <label class="aok"><input type="checkbox" id="aok"> I have read and accept the terms and privacy policy.</label></section>
 <p id="aerr" role="alert"></p><footer><button type="button" id="aback" hidden>Back</button><button type="button" id="anext" disabled>Continue</button></footer></main></div>`;
 document.body.append(w);let step=1,photo="";const q=i=>w.querySelector("#"+i),name=q("aname"),next=q("anext");
 facePicker(q("afaces"),"",v=>{photo=v;showPic(q("apic"),v)});
 const sync=()=>{next.disabled=step===1?!name.value.trim():!q("aok").checked;next.textContent=step===1?"Continue":"Create account";q("a1").hidden=step!==1;q("a2").hidden=step!==2;q("aback").hidden=step===1;w.querySelectorAll("li").forEach((l,i)=>l.classList.toggle("on",i===step-1))};
 name.oninput=sync;q("aok").onchange=sync;q("aback").onclick=()=>{step=1;q("aerr").textContent="";sync()};
 q("afile").onchange=e=>{const f=e.target.files[0];if(!f)return;const im=new Image();im.onload=()=>{const c=document.createElement("canvas"),m=Math.min(im.width,im.height);c.width=c.height=160;c.getContext("2d").drawImage(im,(im.width-m)/2,(im.height-m)/2,m,m,0,0,160,160);photo=c.toDataURL("image/jpeg",.75);showPic(q("apic"),photo);w.querySelectorAll("#afaces button").forEach(b=>b.classList.remove("sel"));URL.revokeObjectURL(im.src)};im.onerror=()=>q("aerr").textContent="That picture could not be read.";im.src=URL.createObjectURL(f)};
 next.onclick=async()=>{const m=q("amail");if(step===1){if(!m.checkValidity()){q("aerr").textContent="Check the email address.";return}q("aerr").textContent="";step=2;return sync()}
  next.disabled=true;try{const r=await api("/api/account",{name:name.value,nickname:q("anick").value,email:m.value,role:q("arole").value,photo,accepted:true});if(!r.account)throw new Error(r.error);window.setProfile(r.account);w.classList.add("out");setTimeout(()=>{w.remove();window.startTour().then(done)},500)}catch(e){q("aerr").textContent=e.message||"Could not save. Try again.";next.disabled=false}};
 w.addEventListener("keydown",e=>{e.stopPropagation();if(e.key==="Enter"&&e.target.tagName==="INPUT"&&!next.disabled)next.click()});sync();name.focus()}
});

/* ---------------- animated faces (original drawings) and the profile panel */
var FACES;
/* 3D characters, pre-rendered so they appear at once. Sheet: 10 x 6 frames; 24 idle, then 36 of that character's own hover move. */
function faces(){if(FACES)return FACES;
 FACES=["Pip","Milo","Mochi","Bolt","Juno","Cosmo","Poppy","Biscuit","Zuzu","Ziggy"].map((n,i)=>({name:n,svg:`<span class="face face3d" data-f="${i}"></span>`}));
 /* load the sheets one at a time and retry, so a busy moment never leaves a face blank */
 const sheets=document.head.appendChild(document.createElement("style"));
 const load=(i,tries)=>{if(i>9)return;const url=`/faces/${i}.webp${tries?"?retry="+tries:""}`,img=new Image();
  img.onload=()=>{sheets.append(`.face3d[data-f="${i}"]{background-image:url("${url}")}`);load(i+1,0)};
  img.onerror=()=>tries<5?setTimeout(load,300*(tries+1),i,tries+1):load(i+1,0);img.src=url};
 load(0,0);
 const still=matchMedia("(prefers-reduced-motion:reduce)");let last=0;
 (function play(now){requestAnimationFrame(play);if(still.matches||document.hidden||now-last<33)return;last=now;
  document.querySelectorAll(".face3d").forEach(el=>{if(!el.offsetParent&&!el.closest("#me"))return;
   const over=(el.closest("button,.aphoto,.pav")||el).matches(":hover,:focus-visible");
   if(over&&el.since===undefined)el.since=now;
   /* a move that has started always finishes, so it never snaps back half-way */
   let t=el.since===undefined?-1:(now-el.since)/1500;if(t>=1){if(over){el.since=now-((t%1)*1500);t%=1}else{el.since=undefined;t=-1}}
   const k=t<0?Math.floor(now/83+el.dataset.f*5)%24:24+Math.floor(t*36);
   el.style.backgroundPosition=`${(k%10)*100/9}% ${Math.floor(k/10)*20}%`})})(0);
 return FACES}
setTimeout(faces,200);
function showPic(el,v,fallback="+"){el.textContent="";el.innerHTML="";el.style.backgroundImage="";const m=/^face:(\d)$/.exec(v||"");if(m)el.innerHTML=faces()[m[1]].svg;else if(v)el.style.backgroundImage=`url(${v})`;else el.textContent=fallback}
function facePicker(box,current,pick){box.className="faces";faces().forEach((f,i)=>{const b=document.createElement("button");b.type="button";b.dataset.name=f.name;b.setAttribute("aria-label",f.name+" face");b.innerHTML=f.svg;b.style.animationDelay=i*55+"ms";if(current==="face:"+i)b.className="sel";b.onclick=()=>{box.querySelectorAll("button").forEach(x=>x.classList.remove("sel"));b.classList.add("sel");pick("face:"+i)};box.append(b)})}
function cropPhoto(file,ok){const im=new Image();im.onload=()=>{const c=document.createElement("canvas"),m=Math.min(im.width,im.height);c.width=c.height=160;c.getContext("2d").drawImage(im,(im.width-m)/2,(im.height-m)/2,m,m,0,0,160,160);URL.revokeObjectURL(im.src);ok(c.toDataURL("image/jpeg",.75))};im.src=URL.createObjectURL(file)}
window.setProfile=a=>{let b=document.getElementById("me");if(!b){b=document.createElement("button");b.id="me";b.type="button";document.body.append(b)}b.innerHTML="<i></i><span></span>";showPic(b.firstChild,a.photo,a.name[0].toUpperCase());b.lastChild.textContent=a.name;b.setAttribute("aria-label","Open your profile");b.onclick=()=>profilePanel(a)};
function profilePanel(a){if(document.getElementById("prof"))return;let photo=a.photo;const w=document.createElement("div");w.id="prof";
 w.innerHTML=`<div class="pcard" role="dialog" aria-label="Your profile"><div class="pcover"><button type="button" class="px">Close</button></div><label class="pav"><span></span><em>Change photo</em><input type="file" accept="image/*" hidden></label><h2></h2><p class="psub"></p><div class="pf"><label>Full name<input data-k="name" maxlength="60"></label><label>What should JARVIS call you?<input data-k="nickname" maxlength="30"></label><label>Email<input data-k="email" type="email" maxlength="100"></label><label>Occupation<input data-k="role" maxlength="60"></label><div>Or pick a face<div class="pfaces"></div></div></div><p class="perr" role="status"></p><button type="button" class="psave">Save changes</button></div>`;
 document.body.append(w);const q=s=>w.querySelector(s),av=q(".pav span"),err=q(".perr");
 const head=x=>{q("h2").textContent=x.name;q(".psub").textContent=[x.role,x.email].filter(Boolean).join(" · ")||"Member since "+x.accepted_at.slice(0,10)};
 head(a);showPic(av,photo,a.name[0]);w.querySelectorAll("[data-k]").forEach(i=>i.value=a[i.dataset.k]||"");
 facePicker(q(".pfaces"),photo,v=>{photo=v;showPic(av,v)});q("input[type=file]").onchange=e=>e.target.files[0]&&cropPhoto(e.target.files[0],v=>{photo=v;showPic(av,v);w.querySelectorAll(".faces .sel").forEach(x=>x.classList.remove("sel"))});
 const close=()=>{w.classList.add("out");setTimeout(()=>w.remove(),350)};q(".px").onclick=close;w.onclick=e=>{if(e.target===w)close()};w.onkeydown=e=>{e.stopPropagation();if(e.key==="Escape")close()};
 const save=q(".psave");save.onclick=async()=>{const d={photo,accepted:true};w.querySelectorAll("[data-k]").forEach(i=>d[i.dataset.k]=i.value);save.disabled=true;err.textContent="";try{const r=await api("/api/account",d);if(!r.account)throw new Error(r.error);a=r.account;head(a);window.setProfile(a);save.textContent="Saved ✓";setTimeout(()=>save.textContent="Save changes",1600)}catch(e){err.textContent=e.message||"Could not save."}save.disabled=false};
 q(".px").focus()}

/* ---------------- welcome tour: after sign-up, and again from Help */
window.startTour=()=>new Promise(done=>{
 if(document.getElementById("tour"))return done();
 window.revealHome();
 const wake=wakePhrase();
 /* [what to highlight, title, text] */
 const STEPS=[
  [null,"Welcome to JARVIS","A one-minute tour of what each part does. You can skip it and replay it later from Help."],
  ['.key[data-k="ai"]',"First, add your API key","JARVIS needs your own AI key to understand you. Create a free one at console.groq.com, then open AI (F4), paste it and press Store. Keep your key private."],
  ["#cmdForm","Give a command","Type here and press Enter, press the mic, tap Right Ctrl, or say “"+wake+"”. Try “Open YouTube”. Web tasks need Google Chrome."],
  ["#cmdForm","Performance mode","Type /perf low here if JARVIS feels slow on your PC, /perf high for smoother visuals, or /perf auto to let it decide."],
  [".col.left","Transcript and activity","What you said, what JARVIS replied and what it did recently."],
  [".col.right","Status and system","Shows whether JARVIS is ready, which AI it uses, and your PC’s CPU, memory, volume and brightness."],
  ["#cmdForm","Slow PC? Use light mode","Type /light on here and press Enter. It cuts animations so JARVIS uses less processor. /light off turns them back on."],
  ['.key[data-k="voice"]',"Voice","Choose how JARVIS sounds, rename it, or set up voice lock."],
  ['.key[data-k="camera"]',"Hands","Control your PC with hand gestures through a camera."],
  [".keys","Toolbar","Stop halts a task, Pill shows a small floating control, Clear empties the transcript and Exit closes JARVIS. Phone shows a paired phone’s screen."],
  ["#helpBtn","Help","Shortcuts, typed commands and this tour are here."]];
 const w=document.createElement("div");w.id="tour";w.setAttribute("role","dialog");w.setAttribute("aria-label","Welcome tour");
 w.innerHTML='<style>#tour{position:fixed;inset:0;z-index:999;font:14px/1.55 "Segoe UI Variable","Segoe UI",system-ui,sans-serif}#tour .tspot{position:fixed;border:1.5px solid #f5f4f0;border-radius:16px;box-shadow:0 0 0 200vmax #08090acc,0 0 0 5px #f5f4f01f;transition:all .45s cubic-bezier(.2,.8,.2,1);pointer-events:none}#tour .tcard{position:fixed;width:min(360px,calc(100vw - 32px));box-sizing:border-box;border-radius:20px;overflow:hidden;background:#1d1e20;color:#f5f4f0;border:1px solid #ffffff24;box-shadow:0 24px 60px #000a;transition:left .45s cubic-bezier(.2,.8,.2,1),top .45s cubic-bezier(.2,.8,.2,1);animation:tin .35s ease both}@keyframes tin{from{opacity:0;transform:translateY(8px)}}#tour .tbar{height:3px;background:#ffffff14}#tour .tbar i{display:block;height:100%;background:#f5f4f0;transition:width .35s}#tour .tbody{padding:1.3rem 1.4rem 1.2rem}#tour header{display:flex;justify-content:space-between;align-items:center}#tour .ticon{width:2.5rem;height:2.5rem;border-radius:12px;background:#ffffff10;border:1px solid #ffffff1c;display:grid;place-items:center}#tour .ticon svg{width:1.3rem;height:1.3rem;fill:none;stroke:currentColor;stroke-width:1.6;stroke-linecap:round;stroke-linejoin:round}#tour small{color:#8b8a86;font-size:.75rem;letter-spacing:.1em;text-transform:uppercase}#tour h3{margin:1rem 0 .4rem;font-size:1.15rem;font-weight:600}#tour p{margin:0 0 1.3rem;color:#b7b6b1;min-height:3.1em}#tour footer{display:flex;gap:.5rem;align-items:center}#tour button{font:inherit;font-weight:600;white-space:nowrap;padding:.5rem 1rem;border-radius:10px;border:1px solid #ffffff24;background:none;color:inherit;cursor:pointer}#tour button:hover{background:#ffffff12}#tour button:focus-visible{outline:2px solid #f5f4f0;outline-offset:2px}#tour .tskip{border:0;padding-left:0;color:#8b8a86;margin-right:auto}#tour .tskip:hover{background:none;color:#f5f4f0}#tour .tnext{background:#f5f4f0;color:#141517;border-color:#f5f4f0}#tour .tnext:hover{background:#fff}@media(prefers-reduced-motion:reduce){#tour *{transition:none!important;animation:none!important}}</style><div class="tspot"></div><div class="tcard"><div class="tbar"><i></i></div><div class="tbody"><header><span class="ticon"></span><small></small></header><h3></h3><p aria-live="polite"></p><footer><button class="tskip">Skip tour</button><button class="tback">Back</button><button class="tnext">Next</button></footer></div></div>';
 document.body.append(w);
 const q=s=>w.querySelector(s),spot=q(".tspot"),card=q(".tcard");let i=0;
 const place=()=>{const el=STEPS[i][0]&&document.querySelector(STEPS[i][0]),r=el&&el.getBoundingClientRect(),c=card.getBoundingClientRect(),W=innerWidth,H=innerHeight,g=14,fit=(v,m)=>Math.max(g,Math.min(v,m-g));
  if(!r||!r.width){Object.assign(spot.style,{left:"50%",top:"50%",width:"0px",height:"0px",opacity:"1",borderColor:"transparent"});card.style.left=(W-c.width)/2+"px";card.style.top=(H-c.height)/2+"px";return}
  const t=Math.max(4,r.top-6),l=Math.max(4,r.left-6);
  Object.assign(spot.style,{left:l+"px",top:t+"px",width:Math.min(W-l-4,r.width+12)+"px",height:Math.min(H-t-4,r.height+12)+"px",borderColor:"#f5f4f0"});
  let x=r.left+r.width/2-c.width/2,y;
  if(r.bottom+g+c.height<H)y=r.bottom+g;else if(r.top-g-c.height>0)y=r.top-g-c.height;else{y=(H-c.height)/2;x=r.left>W/2?r.left-c.width-g:r.right+g}
  card.style.left=fit(x,W-c.width)+"px";card.style.top=fit(y,H-c.height)+"px"};
 const show=()=>{const[,h,t]=STEPS[i];q(".ticon").innerHTML='<svg viewBox="0 0 24 24" aria-hidden="true">'+ICONS[["bolt","key","bolt","wave","tag","bolt","bolt","wave","phone","bolt","tag"][i]]+"</svg>";q(".tbar i").style.width=(i+1)/STEPS.length*100+"%";q("small").textContent="Step "+(i+1)+" of "+STEPS.length;q("h3").textContent=h;q("p").textContent=t;q(".tback").hidden=!i;q(".tnext").textContent=i===STEPS.length-1?"Add my key":"Next";place();q(".tnext").focus()};
 const end=(addKey)=>{w.remove();removeEventListener("keydown",key,true);removeEventListener("resize",place);
  if(!addKey)return done();
  openAi();const m=$("aiModal"),wait=()=>m.classList.contains("open")?setTimeout(wait,300):done();setTimeout(wait,300)};
 const key=e=>{e.stopImmediatePropagation();if(e.key==="Escape")end();else if(e.key==="ArrowRight"&&i<STEPS.length-1){i++;show()}else if(e.key==="ArrowLeft"&&i){i--;show()}else if(/^F\d+$/.test(e.key))e.preventDefault()};
 addEventListener("keydown",key,true);addEventListener("resize",place);
 q(".tskip").onclick=()=>end();q(".tback").onclick=()=>{i--;show()};q(".tnext").onclick=()=>{if(i===STEPS.length-1)return end(true);i++;show()};
 setTimeout(show,450);
});

/* ---------------- update notice: compares this build with the latest GitHub release */
{const APP_VERSION="dev",   // the installer build writes the tag number here
  SITE="https://jarvisconnect.vercel.app/",LATEST="https://api.github.com/repos/arjun152/JARVIS/releases/latest";
 const newer=(a,b)=>a.localeCompare(b,undefined,{numeric:true})>0;
 const check=async()=>{if(APP_VERSION==="dev"||document.getElementById("upd"))return;
  try{const r=await fetch(LATEST,{cache:"no-store"});if(!r.ok)return;const v=String((await r.json()).tag_name||"").replace(/^v/,"");
   if(!v||!newer(v,APP_VERSION))return;
   const w=document.createElement("div");w.id="upd";w.setAttribute("role","status");
   w.style.cssText='position:fixed;top:16px;left:50%;transform:translateX(-50%);z-index:950;display:flex;gap:12px;align-items:center;padding:10px 12px 10px 18px;border-radius:14px;background:#202123;color:#f5f4f0;border:1px solid #ffffff30;box-shadow:0 14px 36px #0008;font:14px "Segoe UI",system-ui,sans-serif;white-space:nowrap';
   const t=document.createElement("span"),go=document.createElement("button"),no=document.createElement("button");
   t.textContent="JARVIS "+v+" is available";go.textContent="Download";no.textContent="Later";
   for(const b of[go,no])b.style.cssText="font:inherit;font-weight:600;padding:6px 14px;border-radius:9px;border:1px solid #ffffff30;background:none;color:inherit;cursor:pointer";
   go.style.background="#f5f4f0";go.style.color="#141517";
   go.onclick=()=>window.open(SITE,"_blank","noopener");no.onclick=()=>w.remove();
   w.append(t,go,no);document.body.append(w)}catch(e){}};
 window.jarvisAccount.then(check);setInterval(check,6*3600*1000)}
