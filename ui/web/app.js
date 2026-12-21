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
  setTimeout(poll, document.hidden ? 800 : camIsOpen() ? 350 : S && S.state !== "idle" ? 100 : 400);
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
  if (s.open_panel === "ai") openAi();
  if (s.open_panel === "voice") openVoice();
  if (s.open_panel === "camera") openCamera();
  renderCamera(s.camera);
  renderVoice(s.voice);
  if (!shown.booted) { shown.booted = true; setTimeout(() => $("boot").classList.add("done"), 1100); }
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
    if (fresh.length) { for (const l of fresh) { log.insertBefore(lineEl(l, true), $("partialLine")); if (logReady && (l.cls === "sys" || l.cls === "err")) toast(l.text, l.cls); } changed = true; }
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
  sel.innerHTML = '<option value="">Current slot</option><option value="new">Next free</option>';
  for (let i = 1; i <= 9; i++) { const o = document.createElement("option"); o.value = i; o.textContent = "Slot " + i; sel.appendChild(o); }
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
  const goalSpin = { idle: .1, listening: .16, thinking: .42, speaking: .22, error: .05 }[state] || .1;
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
  g = ctx.createRadialGradient(cx - R * .25, cy - R * .25, R * .1, cx, cy, R * 1.02);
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
  const speedUp = state === "thinking" ? 3 : 1 + 2 * lv;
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
      ctx.strokeStyle = `rgba(${col},${.8 * V.arcs})`; ctx.lineWidth = w; const a = now / 1000 * sp3 + i;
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
        f.r -= dt * f.v * (.6 + 1.4 * flowAmt); if (f.r < 1.08) { f.r = 1.9 + Math.random() * .7; f.a = Math.random() * TAU; }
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
  const mode = S ? S.perf : "auto", busy = S && (S.state !== "idle" || S.level > .02);
  if (document.body.classList.contains("modal-open")) return 66;      // a panel covers the globe: 15 frames a second is plenty
  if (mode === "high") return 15;
  if (mode === "low") return busy ? 80 : 200;
  if (!document.hasFocus()) return 200;                                // you are working in another window
  return 33;                                                           // auto: a steady 30 fps while you are looking at it
}
function governor(costMs) {
  G.cost = lerp(G.cost, costMs, .08);
  const mode = S ? S.perf : "auto";
  if (mode === "low") G.lvl = 2; else if (mode === "high") G.lvl = 0;
  else if (++frames % 30 === 0) {
    if (G.cost > 9 && G.lvl < 3) G.lvl++; else if (G.cost < 3.5 && G.lvl > 1) G.lvl--;     // lighten when it costs too much, restore when cheap
  }
  if (mode !== "high") G.lvl = Math.max(1, G.lvl);                    // auto: lighter detail pays for the smoother motion
  G.stride = [1, 2, 2, 3][G.lvl];
  const want = G.lvl >= 1 ? 1 : 1.5;
  if (want !== dprLevel) { dprLevel = want; fit(); }
}
function loop(now) {
  requestAnimationFrame(loop);                                         // schedule first: nothing below can end the loop
  if (document.body.classList.contains("cam-open")) return;            // camera view: the dashboard is hidden, draw none of it
  if (last === null) last = now;
  if (now - last < frameGap() - 2) return;                             // frame pacing: do not redraw faster than needed
  const dt = clamp((now - last) / 1000, .001, .08); last = now;        // the first frame's clock can run slightly backwards
  const t0 = performance.now();
  safely(frameGlobe, now, dt);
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
$("helpClose").onclick = () => { $("helpModal").classList.remove("open"); syncModal(); }; $("helpBtn").onclick = () => { $("helpModal").classList.toggle("open"); syncModal(); };
$("aiClose").onclick = closeAi; $("aiModal").addEventListener("mousedown", (e) => { if (e.target.id === "aiModal") closeAi(); });
$("akSave").onclick = async () => {
  const key = $("akKey").value.trim(); if (!key) return note("Paste a key first.", "err");
  const slot = $("akSlot").value; const r = await api("/api/key", { provider: $("akProv").value, slot: slot === "" ? null : slot === "new" ? "new" : Number(slot), key }).catch(() => null);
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
  else if (e.key === "?") { $("helpModal").classList.toggle("open"); syncModal(); }
  else if (!e.ctrlKey && !e.metaKey && !e.altKey && e.key.length === 1 && document.activeElement === document.body) $("cmd").focus();
});

poll(); requestAnimationFrame(loop);
