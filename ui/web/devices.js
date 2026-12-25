/* Phone panel: QR pairing and laptop-to-phone actions, styled like the HUD. Uses KEY from app.js. */
(() => {
  const api = (path, data) => fetch(path, { method: "POST", headers: { "X-Jarvis-Key": KEY, "Content-Type": "application/json" },
    body: JSON.stringify(data || {}) }).then((r) => { if (!r.ok) throw new Error(r.status); return r.json(); });
  /* nothing of ours appears until the intro has played and faded out */
  let introDone = false;
  const intro = new Promise((done) => {
    const boot = document.getElementById("boot");
    const finish = () => setTimeout(() => { introDone = true; done(); }, 950);   // its .7s fade, then a short pause
    if (!boot || boot.classList.contains("done")) return finish();
    new MutationObserver((_, seen) => { if (boot.classList.contains("done")) { seen.disconnect(); finish(); } })
      .observe(boot, { attributes: true, attributeFilter: ["class"] });
  });

  const style = document.createElement("style");
  style.textContent = `
#ph{position:fixed;inset:0;z-index:999;display:grid;place-items:center;background:rgba(4,8,11,.82);backdrop-filter:blur(6px);opacity:0;visibility:hidden;transition:opacity .45s ease,visibility .45s}
#ph.open{opacity:1;visibility:visible}
#ph .panel{translate:0 1.2rem;scale:.97;transition:translate .55s cubic-bezier(.2,.9,.2,1),scale .55s cubic-bezier(.2,.9,.2,1)}
#ph.open .panel{translate:0 0;scale:1}
@media(prefers-reduced-motion:reduce){#ph,#ph .panel{transition:none}}
#ph .panel{width:min(26rem,94vw);max-height:92vh;overflow:auto;padding:3.2rem 1.6rem 1.4rem;background:var(--bg1)}
#ph .grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(17rem,1fr));gap:1.8rem}
#ph h3{font-size:.85rem;letter-spacing:.16em;text-transform:uppercase;color:var(--cyan-hi);margin:0 0 .8rem}
#ph .qr{width:15rem;height:15rem;margin:0 auto;padding:.6rem;background:#fff;border-radius:.6rem;color:#111;display:grid;place-items:center;text-align:center}
#ph .qr svg{width:100%;height:100%}
#ph p,#ph li{color:var(--dim);font-size:.85rem;line-height:1.7}
#ph ol{margin:.9rem 0;padding-left:1.2rem}
#ph code{display:block;font:.75rem Consolas,monospace;color:var(--txt);word-break:break-all;user-select:all}
#ph .status{color:var(--gold-hi);margin-top:.6rem}
#ph .list,#ph .acts{display:flex;flex-wrap:wrap;gap:.5rem;margin-bottom:.9rem}
#ph input{width:100%;box-sizing:border-box;margin-bottom:.7rem;padding:.55rem .8rem;background:var(--bg0);border:1px solid var(--line2);border-radius:.3rem;color:var(--txt);font:inherit}
#ph .get{margin-top:1.2rem;padding-top:1rem;border-top:1px solid var(--line2)}
#ph .get .qr{width:9rem;height:9rem;margin:.6rem 0}
#phAsk{position:fixed;inset:0;z-index:1001;display:none;place-items:center;background:rgba(0,0,0,.85)}
#phAsk>div{width:min(21rem,90vw);padding:1.6rem;border-radius:1.2rem;background:#141414;border:1px solid #333;text-align:center;color:#f2f2f2;box-shadow:0 20px 60px #000}
#phAsk .who{display:grid;place-items:center;width:4rem;height:4rem;margin:0 auto .8rem;border-radius:50%;background:#f2f2f2;color:#111;font-size:1.6rem;font-weight:700}
#phAsk small{opacity:.6;letter-spacing:.08em;text-transform:uppercase}
#phAsk h3{margin:.3rem 0}
#phAsk p{opacity:.7;line-height:1.5}
#phAsk .row{display:flex;gap:.6rem;margin-top:1.2rem}
#phAsk .pill{flex:1;padding:.75rem;color:#f2f2f2;border:1px solid #555}
#phAsk .pill.yes{background:#f2f2f2;color:#111}
#phFind{position:fixed;inset:0;z-index:1000;display:none;place-items:center;background:rgba(0,0,0,.75)}
#phFind>div{width:min(30rem,92vw);max-height:92vh;overflow:auto;padding:1.4rem;border-radius:1.2rem;background:var(--bg1);border:1px solid var(--line2);color:var(--txt)}
#phFind h3{margin:0 0 1rem}
#phFind dl{display:grid;grid-template-columns:auto 1fr;gap:.45rem 1.2rem;margin:0 0 1rem;font-size:.85rem}
#phFind dt{color:var(--dim)}#phFind dd{margin:0;text-align:right}
#phFind .where{padding:1rem;margin-bottom:1rem;border:1px solid var(--line2);border-radius:.9rem;text-align:center;font-size:.85rem}
#phFind input{width:100%;box-sizing:border-box;margin:.9rem 0 .4rem;padding:.55rem .8rem;background:var(--bg0);border:1px solid var(--line2);border-radius:.3rem;color:var(--txt);font:inherit}
#phFind .pill{margin:.2rem;padding:.45rem 1rem}
#phFind .pill:disabled{opacity:.4;cursor:default}
#phGet{margin-left:.4rem;cursor:pointer}
#ph .noapp{display:block;width:100%;margin-top:1.2rem;padding:.9rem 0 0;background:none;border:0;border-top:1px solid var(--line2);color:var(--dim);font:inherit;font-size:.85rem;cursor:pointer}
#ph .noapp u{color:var(--txt)}
#phApp{position:fixed;inset:0;z-index:1002;display:none;overflow:auto;background:#0d0e0f;color:#f4f4f0;text-align:center}
#phApp.open{display:flex}
#phApp canvas{position:fixed;inset:0;width:100%;height:100%;pointer-events:none}
#phApp main{position:relative}
#phApp.open main>:not(.code){animation:phRise .7s cubic-bezier(.2,.9,.2,1) both}
#phApp.open main>:nth-child(2){animation-delay:.07s}#phApp.open main>:nth-child(3){animation-delay:.14s}
#phApp.open main>:nth-child(4){animation-delay:.2s}#phApp.open main>:nth-child(5){animation-delay:.34s}#phApp.open main>:nth-child(6){animation-delay:.42s}
#phApp .pill{transition:transform .2s,box-shadow .2s}
#phApp .pill:hover,#phApp .pill:focus-visible{transform:translateY(-2px);box-shadow:0 .5rem 1.4rem rgba(255,255,255,.14)}
#phApp .pill:active{transform:scale(.96)}
@keyframes phRise{from{opacity:0;translate:0 1.4rem;filter:blur(6px)}}
@media(prefers-reduced-motion:reduce){#phApp *{animation:none!important;transition:none!important}}
#phApp main{margin:auto;padding:3.5rem 1rem 1.5rem}
#phApp small{letter-spacing:.3em;color:#9a9a96}
#phApp h2{margin:.5rem 0;font-size:clamp(1.5rem,4vh,2.4rem);font-weight:600}
#phApp p{margin:.7rem 0;color:#b4b4b0}
#phApp .code{width:min(22rem,44vh,80vw);aspect-ratio:1;margin:1rem auto;padding:1rem;box-sizing:border-box;background:#fff;border-radius:1.4rem;box-shadow:0 0 0 .6rem rgba(255,255,255,.08),0 1.5rem 4rem #000}
#phApp .code svg{width:100%;height:100%}
#phApp .pill{margin:0 .3rem;padding:.65rem 1.4rem;color:#f4f4f0;background:#1c1d1e;border:1px solid #444;cursor:pointer}
#phApp .go{background:#f4f4f0;color:#111}
#phApp .back{position:fixed;top:1rem;left:1rem;z-index:1}
#phApp .back i{display:inline-block;font-style:normal;transition:translate .25s cubic-bezier(.2,1.8,.4,1)}
#phApp .back:hover i,#phApp .back:focus-visible i{translate:-.3rem 0}
#phApp.open .back{animation:phSlide .5s .15s cubic-bezier(.2,1.5,.4,1) both}
@keyframes phSlide{from{opacity:0;translate:-2rem 0}}
#phApp.leaving canvas,#phApp.leaving main>:not(.code),#phApp.leaving .back{opacity:0;translate:0 .6rem;transition:opacity .22s,translate .22s}
#phOpen{margin-left:.4rem;cursor:pointer}
.col.right #phCard{padding:.8rem}
#phCard small,#phCard p{color:var(--mute);font-size:.75rem;margin:0}
#phCard h5{display:flex;justify-content:space-between;margin:.8rem 0 .35rem;font-size:.75rem;font-weight:500;color:var(--mute)}
#phCard h5:first-child{margin-top:0}
.dv{margin-bottom:.4rem;border:1px solid var(--line2);border-radius:14px;overflow:hidden;transition:border-color .25s,background .25s}
.dv:hover,.dv.open{background:rgba(128,128,128,.09)}.dv.open{border-color:var(--txt)}
.dv button{font:inherit;color:var(--txt);cursor:pointer}
.dv button:focus-visible,#phCard .scan:focus-visible{outline:2px solid var(--txt);outline-offset:-2px}
.dv .row{display:flex;align-items:center;gap:.7rem;width:100%;padding:.6rem .7rem;background:none;border:0;text-align:left}
.dv .av{position:relative;flex:none;width:2.4rem;height:2.4rem}
.dv .av i{display:grid;place-items:center;width:100%;height:100%;border-radius:50%;overflow:hidden;background:rgba(128,128,128,.25) center/cover;font-style:normal;font-weight:600}
.dv .av b{position:absolute;right:-1px;bottom:-1px;width:.7rem;height:.7rem;border-radius:50%;background:#8a8a8a;border:2px solid var(--bg1)}
.dv.live .av b{background:#35b566}.dv.live .av b::after{content:"";position:absolute;inset:-2px;border-radius:50%;border:2px solid #35b566;animation:dvPing 2.2s ease-out infinite}
.dv.off .av i{filter:grayscale(1);opacity:.55}
.dv .who{flex:1;min-width:0;display:flex;flex-direction:column;gap:.1rem}
.dv .who span,.dv .who small{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.dv .who span{font-size:.86rem;font-weight:500}
.dv .chev{width:.45rem;height:.45rem;flex:none;border:solid var(--mute);border-width:0 1.5px 1.5px 0;rotate:45deg;transition:rotate .3s}
.dv.open .chev{rotate:225deg}
.dv .more{display:grid;grid-template-rows:0fr;visibility:hidden;transition:grid-template-rows .35s cubic-bezier(.2,.8,.2,1),visibility .35s}
.dv.open .more{grid-template-rows:1fr;visibility:visible}
.dv .more>div{min-height:0;overflow:hidden}
.dv .acts{display:grid;grid-template-columns:1fr 1fr;gap:.35rem;padding:.1rem .7rem .7rem}
.dv .acts button{padding:.45rem .3rem;border-radius:99px;border:1px solid var(--line2);background:none;font-size:.76rem;transition:background .2s,scale .15s,opacity .2s}
.dv .acts button:hover{background:rgba(128,128,128,.18)}.dv .acts button:active{scale:.95}.dv .acts button:disabled{opacity:.45;cursor:wait}
.dv .acts .del{color:#e5674f}.dv .acts .sure{background:#c8432b;border-color:#c8432b;color:#fff}
.dv .acts .sure:hover{background:#b23a25}
#phCard .scan{display:flex;align-items:center;justify-content:center;gap:.6rem;width:100%;margin:.8rem 0 .2rem;padding:.7rem;border-radius:99px;border:0;background:var(--txt);color:var(--bg0);font:inherit;font-size:.82rem;font-weight:600;cursor:pointer;transition:translate .2s,scale .15s}
#phCard .scan:hover{translate:0 -2px}#phCard .scan:active{scale:.97}
#phCard .scan i{width:.5rem;height:.5rem;border-radius:50%;background:currentColor;animation:dvRing 1.8s ease-out infinite}
#phNear{position:fixed;inset:0;z-index:1000;display:grid;place-items:center;background:rgba(0,0,0,.72);opacity:0;visibility:hidden;transition:opacity .3s,visibility .3s}
#phNear.open{opacity:1;visibility:visible}
#phNear>div{width:min(24rem,92vw);max-height:88vh;overflow:auto;padding:1.4rem;border-radius:1.4rem;background:var(--bg1);border:1px solid var(--line2);color:var(--txt);text-align:center;translate:0 1rem;transition:translate .4s cubic-bezier(.2,.9,.2,1)}
#phNear.open>div{translate:0 0}
#phNear h3{font-size:1.05rem}#phNear p{margin:.3rem 0;color:var(--mute);font-size:.8rem}
#phNear .pulse{position:relative;width:7rem;height:7rem;margin:.6rem auto;display:grid;place-items:center}
#phNear .pulse::before{content:"";width:1rem;height:1rem;border-radius:50%;background:var(--txt)}
#phNear .pulse i{position:absolute;inset:0;border-radius:50%;border:1px solid var(--txt);opacity:0}
#phNear.scanning .pulse i{animation:dvWave 1.8s ease-out infinite}#phNear .pulse i:nth-child(2){animation-delay:.6s}#phNear .pulse i:nth-child(3){animation-delay:1.2s}
#phNear ul{list-style:none;padding:0;margin:.8rem 0;text-align:left}
#phNear li{display:flex;align-items:center;gap:.7rem;padding:.6rem;border-bottom:1px solid var(--line2);animation:dvIn .4s both}
#phNear li .av{flex:none;width:2.4rem;height:2.4rem;border-radius:50%;overflow:hidden;display:grid;place-items:center;background:rgba(128,128,128,.25) center/cover;font-weight:600}
#phNear li .t{display:flex;flex-direction:column}#phNear li small{color:var(--mute);font-size:.74rem}
#phNear .pill{margin:.2rem;padding:.5rem 1.2rem}
#phNear{background:rgba(6,7,9,.86);backdrop-filter:blur(14px)}
#phNear>div{width:min(23rem,92vw);padding:1.6rem 1.5rem 1.3rem;border-radius:1.6rem;box-shadow:0 2rem 5rem #000a}
#phNear .pulse{width:11rem;height:11rem;margin:1.2rem auto 1rem;border-radius:50%;border:1px solid var(--line2);
  background:radial-gradient(circle,transparent 32%,var(--line2) 32.6%,transparent 33.4%,transparent 65%,var(--line2) 65.6%,transparent 66.4%);transition:width .4s,height .4s,margin .4s}
#phNear .pulse::before{display:none}
#phNear .pulse i{display:none}
#phNear .sweep{position:absolute;inset:0;border-radius:50%;opacity:0;transition:opacity .4s;
  background:conic-gradient(from 0deg,transparent 0 250deg,rgba(150,160,170,.04) 260deg,rgba(150,160,170,.45) 359deg,transparent 360deg)}
#phNear.scanning .sweep{opacity:1;animation:dvSpin 2.4s linear infinite}
#phNear .core{position:relative;display:grid;place-items:center;width:3.2rem;height:3.2rem;border-radius:50%;background:var(--txt);color:var(--bg1)}
#phNear .core svg{width:1.6rem;height:1.6rem;fill:none;stroke:currentColor;stroke-width:1.6;stroke-linecap:round;stroke-linejoin:round}
#phNear:not(.scanning) .pulse{width:6rem;height:6rem;margin:.9rem auto}
#phNear .track{height:3px;margin:.9rem 2.5rem 0;border-radius:9px;overflow:hidden;background:var(--line2);visibility:hidden}
#phNear.scanning .track{visibility:visible}
#phNear .track b{display:block;height:100%;background:var(--txt);transform-origin:left}

#phNear li{border:1px solid var(--line2);border-radius:14px;margin-bottom:.4rem}
#phNear .foot{display:flex;gap:.5rem;margin-top:1.1rem}
#phNear .foot .pill{flex:1;margin:0;padding:.65rem;border-radius:99px;border:1px solid var(--line2);background:none;color:var(--txt);cursor:pointer}
#phNear .foot .again{background:var(--txt);border-color:var(--txt);color:var(--bg0);font-weight:600}
#phNear.scanning .again{display:none}
#phNear>div{width:min(32rem,94vw);max-height:94vh;padding:2.2rem 2.2rem 1.8rem}
#phNear h3{font-size:1.45rem}#phNear p{font-size:.92rem}
#phNear .pulse{width:min(17rem,38vh);height:min(17rem,38vh);margin:1.6rem auto 1.3rem}
#phNear .core{width:4.4rem;height:4.4rem}#phNear .core svg{width:2.2rem;height:2.2rem}
#phNear:not(.scanning) .pulse{width:7rem;height:7rem}
#phNear .track{height:5px;margin:1rem 1rem 0}
#phNear .pct{margin-top:.5rem;font-size:.8rem;color:var(--mute)}
#phNear:not(.scanning) .pct{display:none}
#phNear li{padding:.8rem}#phNear li .av{width:3rem;height:3rem}
#phNear .foot .pill{padding:.85rem;font-size:.9rem}
@keyframes dvSpin{to{rotate:360deg}}
@keyframes dvFill{from{transform:scaleX(0)}}
@keyframes dvPing{from{scale:1;opacity:.8}70%,to{scale:2;opacity:0}}
@keyframes dvRing{from{box-shadow:0 0 0 0 currentColor}to{box-shadow:0 0 0 .6rem transparent}}
@keyframes dvWave{from{scale:.15;opacity:.9}to{scale:1;opacity:0}}
@keyframes dvIn{from{opacity:0;translate:0 .6rem}}
@media(prefers-reduced-motion:reduce){.dv,.dv *,#phNear,#phNear *,#phCard .scan i{animation:none!important;transition:none!important}}
#phCard .add{background:none;border:0;padding:.3rem 0 0;color:var(--txt);font:inherit;font-size:.78rem;text-decoration:underline;cursor:pointer}`;
  document.head.append(style);

  const open = document.createElement("button");
  open.id = "phOpen"; open.className = "pill"; open.textContent = "PHONE · F8"; open.title = "Connect and control your phone";
  const getApp = document.createElement("button");
  getApp.id = "phGet"; getApp.className = "pill"; getApp.textContent = "GET ANDROID APP";
  document.querySelector(".mark").append(open, getApp);

  const card = document.createElement("div");
  card.id = "phCard"; card.className = "panel";
  card.innerHTML = `<div class="tab"><b>Paired devices</b><em></em></div><div class="devs"></div><input type="file" accept="image/*" hidden><p aria-live="polite">Loading…</p><button class="scan"><i></i>Look for nearby devices</button><button class="add new">+ Add a phone</button>`;
  document.querySelector(".col.right").prepend(card);

  const box = document.createElement("div");
  box.id = "ph";
  box.innerHTML = `<div class="panel cyan" role="dialog" aria-label="Phone">
<div class="tab cyan"><b>Phone link</b><i></i><em>PAIR AND CONTROL</em></div>
<button class="closer" aria-label="Close">×</button>
<div class="grid">
 <section><h3>Pair a phone</h3><div class="qr">Loading…</div>
  <ol><li>Open the JARVIS app on your phone</li><li>Tap Scan QR code</li><li>Point the camera at this code</li></ol>
  <p>Can't scan? Enter this address and code in the app:<code></code></p><p class="status"></p></section>
</div><button class="noapp">Don’t have the Android app? <u>Click here</u></button></div>`;
  document.body.append(box);
  const q = (s) => box.querySelector(s);
  const ask = document.createElement("div");
  ask.id = "phAsk";
  ask.innerHTML = '<div role="alertdialog" aria-label="Pairing request"><span class="who"></span><small>Pairing request</small><h3></h3><p>Accept only if this is your device. It will be able to control this laptop.</p><div class="row"><button class="pill no">Reject</button><button class="pill go yes">Accept</button></div></div>';
  document.body.append(ask);
  let asking = "", later = "";
  /* a close button that stays in the corner while its popup scrolls */
  const addClose = (panel, onclose) => {
    const x = document.createElement("button");
    x.type = "button"; x.className = "xclose"; x.textContent = "×"; x.setAttribute("aria-label", "Close"); x.onclick = onclose;
    panel.prepend(x);
  };
  const css = document.createElement("style");
  css.textContent = ".xclose{position:sticky;top:0;float:right;z-index:5;width:2.2rem;height:2.2rem;margin:0 0 .2rem .4rem;border-radius:50%;border:1px solid var(--line2);background:var(--bg1);color:var(--txt);font-size:1.3rem;line-height:1;cursor:pointer}#ph .closer{display:none}#ph .panel>.xclose{position:absolute;top:.6rem;right:.6rem;float:none;margin:0}";
  document.head.append(css);
  addClose(ask.firstElementChild, () => { later = asking; ask.style.display = "none"; });
  const reply = (yes) => api("/api/devices", { answer: asking, yes }).then(() => { ask.style.display = "none"; watch(); });
  ask.querySelector("button.no").onclick = () => reply(false);
  ask.querySelector("button.yes").onclick = () => reply(true);
  function drawAsk(all) {
    if (!introDone) return;
    const next = all.find((p) => p.waiting);
    asking = next ? next.id : "";
    ask.style.display = next && next.id !== later ? "grid" : "none";
    if (next) { ask.querySelector("h3").textContent = `Pair with ${next.name}?`; ask.querySelector(".who").textContent = (next.name || "?")[0].toUpperCase(); }
  }
  /* full-screen download page; the QR is built in, so it works offline and without extra modules */
  const APP_URL = "https://jarvisconnect.vercel.app/";
  const dl = document.createElement("div");
  dl.id = "phApp"; dl.setAttribute("role", "dialog"); dl.setAttribute("aria-modal", "true"); dl.setAttribute("aria-label", "Get the Android app");
  dl.innerHTML = `<button class="pill back"><i>←</i> Back</button><canvas aria-hidden="true"></canvas><main><small>JARVIS FOR ANDROID</small><h2>Your laptop, in your pocket</h2>
    <p>Scan with your phone’s camera to open the download page</p><div class="code"><svg width="33mm" height="33mm" version="1.1" viewBox="0 0 33 33" xmlns="http://www.w3.org/2000/svg"><path d="M2,2H3V3H2zM3,2H4V3H3zM4,2H5V3H4zM5,2H6V3H5zM6,2H7V3H6zM7,2H8V3H7zM8,2H9V3H8zM10,2H11V3H10zM12,2H13V3H12zM17,2H18V3H17zM18,2H19V3H18zM21,2H22V3H21zM22,2H23V3H22zM24,2H25V3H24zM25,2H26V3H25zM26,2H27V3H26zM27,2H28V3H27zM28,2H29V3H28zM29,2H30V3H29zM30,2H31V3H30zM2,3H3V4H2zM8,3H9V4H8zM10,3H11V4H10zM14,3H15V4H14zM16,3H17V4H16zM17,3H18V4H17zM20,3H21V4H20zM22,3H23V4H22zM24,3H25V4H24zM30,3H31V4H30zM2,4H3V5H2zM4,4H5V5H4zM5,4H6V5H5zM6,4H7V5H6zM8,4H9V5H8zM11,4H12V5H11zM12,4H13V5H12zM15,4H16V5H15zM16,4H17V5H16zM17,4H18V5H17zM22,4H23V5H22zM24,4H25V5H24zM26,4H27V5H26zM27,4H28V5H27zM28,4H29V5H28zM30,4H31V5H30zM2,5H3V6H2zM4,5H5V6H4zM5,5H6V6H5zM6,5H7V6H6zM8,5H9V6H8zM10,5H11V6H10zM13,5H14V6H13zM14,5H15V6H14zM18,5H19V6H18zM19,5H20V6H19zM21,5H22V6H21zM24,5H25V6H24zM26,5H27V6H26zM27,5H28V6H27zM28,5H29V6H28zM30,5H31V6H30zM2,6H3V7H2zM4,6H5V7H4zM5,6H6V7H5zM6,6H7V7H6zM8,6H9V7H8zM11,6H12V7H11zM13,6H14V7H13zM15,6H16V7H15zM19,6H20V7H19zM21,6H22V7H21zM22,6H23V7H22zM24,6H25V7H24zM26,6H27V7H26zM27,6H28V7H27zM28,6H29V7H28zM30,6H31V7H30zM2,7H3V8H2zM8,7H9V8H8zM11,7H12V8H11zM16,7H17V8H16zM20,7H21V8H20zM21,7H22V8H21zM24,7H25V8H24zM30,7H31V8H30zM2,8H3V9H2zM3,8H4V9H3zM4,8H5V9H4zM5,8H6V9H5zM6,8H7V9H6zM7,8H8V9H7zM8,8H9V9H8zM10,8H11V9H10zM12,8H13V9H12zM14,8H15V9H14zM16,8H17V9H16zM18,8H19V9H18zM20,8H21V9H20zM22,8H23V9H22zM24,8H25V9H24zM25,8H26V9H25zM26,8H27V9H26zM27,8H28V9H27zM28,8H29V9H28zM29,8H30V9H29zM30,8H31V9H30zM10,9H11V10H10zM11,9H12V10H11zM13,9H14V10H13zM14,9H15V10H14zM15,9H16V10H15zM16,9H17V10H16zM19,9H20V10H19zM20,9H21V10H20zM2,10H3V11H2zM4,10H5V11H4zM5,10H6V11H5zM7,10H8V11H7zM8,10H9V11H8zM9,10H10V11H9zM12,10H13V11H12zM14,10H15V11H14zM15,10H16V11H15zM16,10H17V11H16zM18,10H19V11H18zM19,10H20V11H19zM20,10H21V11H20zM21,10H22V11H21zM22,10H23V11H22zM24,10H25V11H24zM27,10H28V11H27zM29,10H30V11H29zM30,10H31V11H30zM4,11H5V12H4zM5,11H6V12H5zM6,11H7V12H6zM12,11H13V12H12zM13,11H14V12H13zM17,11H18V12H17zM18,11H19V12H18zM21,11H22V12H21zM22,11H23V12H22zM23,11H24V12H23zM24,11H25V12H24zM25,11H26V12H25zM26,11H27V12H26zM30,11H31V12H30zM8,12H9V13H8zM9,12H10V13H9zM11,12H12V13H11zM16,12H17V13H16zM17,12H18V13H17zM24,12H25V13H24zM25,12H26V13H25zM26,12H27V13H26zM28,12H29V13H28zM29,12H30V13H29zM3,13H4V14H3zM5,13H6V14H5zM7,13H8V14H7zM9,13H10V14H9zM10,13H11V14H10zM15,13H16V14H15zM16,13H17V14H16zM17,13H18V14H17zM23,13H24V14H23zM24,13H25V14H24zM25,13H26V14H25zM30,13H31V14H30zM2,14H3V15H2zM5,14H6V15H5zM8,14H9V15H8zM10,14H11V15H10zM13,14H14V15H13zM14,14H15V15H14zM19,14H20V15H19zM25,14H26V15H25zM27,14H28V15H27zM28,14H29V15H28zM2,15H3V16H2zM3,15H4V16H3zM9,15H10V16H9zM10,15H11V16H10zM12,15H13V16H12zM13,15H14V16H13zM14,15H15V16H14zM15,15H16V16H15zM19,15H20V16H19zM21,15H22V16H21zM23,15H24V16H23zM24,15H25V16H24zM28,15H29V16H28zM29,15H30V16H29zM30,15H31V16H30zM7,16H8V17H7zM8,16H9V17H8zM16,16H17V17H16zM19,16H20V17H19zM21,16H22V17H21zM22,16H23V17H22zM24,16H25V17H24zM26,16H27V17H26zM28,16H29V17H28zM29,16H30V17H29zM30,16H31V17H30zM6,17H7V18H6zM10,17H11V18H10zM11,17H12V18H11zM12,17H13V18H12zM13,17H14V18H13zM14,17H15V18H14zM15,17H16V18H15zM18,17H19V18H18zM22,17H23V18H22zM24,17H25V18H24zM26,17H27V18H26zM29,17H30V18H29zM2,18H3V19H2zM3,18H4V19H3zM7,18H8V19H7zM8,18H9V19H8zM11,18H12V19H11zM14,18H15V19H14zM17,18H18V19H17zM20,18H21V19H20zM22,18H23V19H22zM23,18H24V19H23zM26,18H27V19H26zM27,18H28V19H27zM29,18H30V19H29zM3,19H4V20H3zM7,19H8V20H7zM10,19H11V20H10zM11,19H12V20H11zM15,19H16V20H15zM17,19H18V20H17zM18,19H19V20H18zM22,19H23V20H22zM25,19H26V20H25zM27,19H28V20H27zM28,19H29V20H28zM29,19H30V20H29zM2,20H3V21H2zM4,20H5V21H4zM5,20H6V21H5zM7,20H8V21H7zM8,20H9V21H8zM9,20H10V21H9zM10,20H11V21H10zM12,20H13V21H12zM14,20H15V21H14zM17,20H18V21H17zM23,20H24V21H23zM25,20H26V21H25zM26,20H27V21H26zM28,20H29V21H28zM5,21H6V22H5zM10,21H11V22H10zM13,21H14V22H13zM14,21H15V22H14zM19,21H20V22H19zM20,21H21V22H20zM21,21H22V22H21zM23,21H24V22H23zM24,21H25V22H24zM25,21H26V22H25zM28,21H29V22H28zM3,22H4V23H3zM4,22H5V23H4zM5,22H6V23H5zM6,22H7V23H6zM8,22H9V23H8zM10,22H11V23H10zM15,22H16V23H15zM19,22H20V23H19zM20,22H21V23H20zM22,22H23V23H22zM23,22H24V23H23zM24,22H25V23H24zM25,22H26V23H25zM26,22H27V23H26zM27,22H28V23H27zM28,22H29V23H28zM10,23H11V24H10zM11,23H12V24H11zM12,23H13V24H12zM14,23H15V24H14zM15,23H16V24H15zM16,23H17V24H16zM18,23H19V24H18zM19,23H20V24H19zM20,23H21V24H20zM22,23H23V24H22zM26,23H27V24H26zM27,23H28V24H27zM28,23H29V24H28zM29,23H30V24H29zM30,23H31V24H30zM2,24H3V25H2zM3,24H4V25H3zM4,24H5V25H4zM5,24H6V25H5zM6,24H7V25H6zM7,24H8V25H7zM8,24H9V25H8zM10,24H11V25H10zM13,24H14V25H13zM15,24H16V25H15zM19,24H20V25H19zM20,24H21V25H20zM21,24H22V25H21zM22,24H23V25H22zM24,24H25V25H24zM26,24H27V25H26zM27,24H28V25H27zM29,24H30V25H29zM2,25H3V26H2zM8,25H9V26H8zM10,25H11V26H10zM12,25H13V26H12zM13,25H14V26H13zM18,25H19V26H18zM22,25H23V26H22zM26,25H27V26H26zM27,25H28V26H27zM29,25H30V26H29zM30,25H31V26H30zM2,26H3V27H2zM4,26H5V27H4zM5,26H6V27H5zM6,26H7V27H6zM8,26H9V27H8zM11,26H12V27H11zM16,26H17V27H16zM17,26H18V27H17zM18,26H19V27H18zM19,26H20V27H19zM20,26H21V27H20zM22,26H23V27H22zM23,26H24V27H23zM24,26H25V27H24zM25,26H26V27H25zM26,26H27V27H26zM28,26H29V27H28zM29,26H30V27H29zM2,27H3V28H2zM4,27H5V28H4zM5,27H6V28H5zM6,27H7V28H6zM8,27H9V28H8zM10,27H11V28H10zM11,27H12V28H11zM14,27H15V28H14zM16,27H17V28H16zM17,27H18V28H17zM18,27H19V28H18zM23,27H24V28H23zM25,27H26V28H25zM26,27H27V28H26zM27,27H28V28H27zM30,27H31V28H30zM2,28H3V29H2zM4,28H5V29H4zM5,28H6V29H5zM6,28H7V29H6zM8,28H9V29H8zM10,28H11V29H10zM11,28H12V29H11zM12,28H13V29H12zM13,28H14V29H13zM15,28H16V29H15zM16,28H17V29H16zM19,28H20V29H19zM20,28H21V29H20zM22,28H23V29H22zM25,28H26V29H25zM28,28H29V29H28zM30,28H31V29H30zM2,29H3V30H2zM8,29H9V30H8zM11,29H12V30H11zM14,29H15V30H14zM16,29H17V30H16zM17,29H18V30H17zM20,29H21V30H20zM22,29H23V30H22zM24,29H25V30H24zM27,29H28V30H27zM29,29H30V30H29zM2,30H3V31H2zM3,30H4V31H3zM4,30H5V31H4zM5,30H6V31H5zM6,30H7V31H6zM7,30H8V31H7zM8,30H9V31H8zM10,30H11V31H10zM11,30H12V31H11zM12,30H13V31H12zM15,30H16V31H15zM16,30H17V31H16zM20,30H21V31H20zM21,30H22V31H21zM22,30H23V31H22zM23,30H24V31H23zM24,30H25V31H24zM25,30H26V31H25zM26,30H27V31H26zM29,30H30V31H29z" fill="#000000" fill-opacity="1" fill-rule="nonzero" stroke="none"/></svg></div>
    <p>Can’t scan? Open it on this computer</p>
    <div><button class="pill go">Download for Android →</button><button class="pill copy">Copy link</button></div></main>`;
  document.body.append(dl);
  /* dot field: dots drift in a slow wave, move away from the pointer and spring back; a click sends a ripple */
  const sky = dl.querySelector("canvas"), calm = matchMedia("(prefers-reduced-motion:reduce)");
  let dots = [], rings = [], frame = 0, prev = 0, mx = -999, my = -999, w = 0, h = 0;
  function layout() {
    const k = devicePixelRatio; w = innerWidth; h = innerHeight;
    sky.width = w * k; sky.height = h * k; sky.getContext("2d").setTransform(k, 0, 0, k, 0, 0);
    dots = [];
    for (let y = 12; y < h; y += 26) for (let x = 12; x < w; x += 26) dots.push({ x, y, dx: 0, dy: 0, vx: 0, vy: 0 });
  }
  function paint(t) {
    frame = calm.matches ? 0 : requestAnimationFrame(paint);
    const step = Math.min((t - prev) / 16.7 || 1, 2); prev = t;
    const g = sky.getContext("2d"); g.clearRect(0, 0, w, h); g.fillStyle = "#fff";
    rings = rings.filter((r) => t - r.t < 1400);
    for (const d of dots) {
      const ex = d.x + d.dx - mx, ey = d.y + d.dy - my, far = Math.hypot(ex, ey) || 1, near = Math.max(0, 1 - far / 140);
      let glow = near, push = near * 1.5;
      let ux = ex / far, uy = ey / far;
      d.vx += (ux * push - d.dx * 0.05) * step; d.vy += (uy * push - d.dy * 0.05) * step;
      for (const r of rings) {
        const rx = d.x - r.x, ry = d.y - r.y, dist = Math.hypot(rx, ry) || 1, age = (t - r.t) / 1400;
        const hit = Math.max(0, 1 - Math.abs(dist - age * 900) / 40) * (1 - age);
        d.vx += (rx / dist) * hit * 1.6 * step; d.vy += (ry / dist) * hit * 1.6 * step; glow = Math.max(glow, hit);
      }
      d.vx *= 0.86 ** step; d.vy *= 0.86 ** step; d.dx += d.vx * step; d.dy += d.vy * step;
      const wave = calm.matches ? 0 : (Math.sin(d.x * 0.012 + d.y * 0.018 - t * 0.0012) + 1) / 2;
      g.globalAlpha = Math.min(1, 0.07 + wave * 0.1 + glow * 0.8);
      g.beginPath(); g.arc(d.x + d.dx, d.y + d.dy, 1 + wave * 0.5 + glow * 2.2, 0, 7); g.fill();
    }
  }
  dl.addEventListener("pointermove", (e) => {
    if (calm.matches) return;
    mx = e.clientX; my = e.clientY;
  });
  dl.addEventListener("pointerleave", () => (mx = my = -999));
  dl.addEventListener("pointerdown", (e) => { if (!calm.matches) rings.push({ x: e.clientX, y: e.clientY, t: performance.now() }); });
  addEventListener("resize", () => { if (dl.classList.contains("open")) { layout(); if (calm.matches) paint(0); } });

  let leaving = 0;
  const showApp = () => {
    clearTimeout(leaving); dl.classList.remove("leaving"); dl.classList.add("open"); dl.querySelector(".back").focus();
    cancelAnimationFrame(frame); layout();
    rings = calm.matches ? [] : [{ x: w / 2, y: h / 2, t: performance.now() }];    // opening ripple
    frame = requestAnimationFrame(paint);
  };
  const hideApp = () => {
    dl.classList.add("leaving");
    leaving = setTimeout(() => { dl.classList.remove("open", "leaving"); cancelAnimationFrame(frame); }, calm.matches ? 0 : 230);
  };
  dl.querySelector(".back").onclick = hideApp;
  dl.querySelector(".go").onclick = () => window.open(APP_URL, "_blank", "noopener");
  dl.querySelector(".copy").onclick = async (e) => {
    const b = e.currentTarget;
    try { await navigator.clipboard.writeText(APP_URL); b.textContent = "Copied ✓"; } catch { b.textContent = "Couldn’t copy"; }
    setTimeout(() => (b.textContent = "Copy link"), 2000);
  };
  q(".noapp").onclick = showApp;
  addEventListener("keydown", (e) => { if (e.key === "Escape" && dl.classList.contains("open")) { e.stopImmediatePropagation(); hideApp(); } }, true);
  let selected = "", timer = 0, ticks = 0, before = null, phones = [];

  const pill = (text, fn, parent) => {
    const b = document.createElement("button");
    b.className = "pill"; b.textContent = text; b.onclick = fn; parent.append(b); return b;
  };

  const stateOf = (p) => (p.off ? "Disconnected" : p.near ? "Nearby" : p.online ? "Connected" : "Offline");
  const typeOf = (p) => ({ phone: p.name === "Browser" ? "Phone browser" : "Phone", tablet: "Tablet",
    laptop: p.name === "Browser" ? "Computer browser" : "Laptop", browser: "Web browser" })[p.kind] || "Device";
  const isLive = (p) => !p.off && (p.near || p.online);
  const GROUPS = [["Phones", ["phone"]], ["Tablets", ["tablet"]], ["Laptops", ["laptop"]], ["Browsers", ["browser"]]];
  const calmUi = matchMedia("(prefers-reduced-motion:reduce)");
  let profile = null, open_ = "";
  const loadProfile = () => api("/api/account").then((r) => { profile = r.account; drawPhones(); }).catch(() => {});

  /* a device's own photo, else the account's profile picture, else its initial */
  function face(el, p) {
    const pic = p.pic || (profile && profile.photo) || "", initial = p.name.slice(0, 1).toUpperCase();
    if (el.dataset.pic === pic + initial) return;
    el.dataset.pic = pic + initial;
    if (typeof showPic === "function") return showPic(el, pic, initial);
    el.textContent = pic ? "" : initial; el.style.backgroundImage = pic ? `url("${pic}")` : "";
  }

  function choose(id) {
    selected = id; drawPhones(); api("/api/devices", { select: id }).catch(() => {});
  }

  const rows = new Map(), list = card.querySelector(".devs");
  async function change(row, body) {
    row.querySelectorAll(".acts button").forEach((b) => (b.disabled = true));
    try {
      await api("/api/devices", body);
      if (body.remove) {
        if (!calmUi.matches) await row.animate([{ height: row.offsetHeight + "px", opacity: 1, translate: "0 0" },
          { height: "0px", opacity: 0, translate: "3rem 0", marginBottom: 0, borderWidth: 0 }], { duration: 380, easing: "cubic-bezier(.4,0,.2,1)", fill: "forwards" }).finished;
        open_ = "";
      }
      await watch();
    } catch { card.querySelector("p").textContent = "That didn’t work. Reopen JARVIS and try again."; }
    row.querySelectorAll(".acts button").forEach((b) => (b.disabled = false));
  }

  function makeRow(id) {
    const row = document.createElement("div");
    row.className = "dv";
    row.innerHTML = `<button class="row" aria-expanded="false"><span class="av"><i></i><b></b></span><span class="who"><span></span><small></small></span><span class="chev"></span></button>
      <div class="more"><div><div class="acts"><button class="link"></button><button class="find">Find</button><button class="photo">Set photo</button><button class="del">Remove</button></div></div></div>`;
    const $ = (s) => row.querySelector(s), del = $(".del");
    let armed = 0;
    row.disarm = () => { clearTimeout(armed); armed = 0; del.classList.remove("sure"); del.textContent = "Remove"; };
    $(".row").onclick = () => {
      open_ = open_ === id ? "" : id;
      rows.forEach((r) => r.disarm());
      choose(id);
    };
    $(".link").onclick = () => change(row, phones.find((p) => p.id === id)?.off ? { connect: id } : { disconnect: id });
    $(".find").onclick = () => { choose(id); f(".note").textContent = ""; drawFind(); find.style.display = "grid"; };
    $(".photo").onclick = () => { choose(id); file.click(); };
    del.onclick = () => {                       // first press asks, second press removes
      if (armed) { row.disarm(); return change(row, { remove: id }); }
      del.classList.add("sure"); del.textContent = "Confirm remove";
      armed = setTimeout(row.disarm, 4000);
    };
    if (!calmUi.matches) row.animate([{ opacity: 0, translate: "0 .6rem" }, { opacity: 1, translate: "0 0" }], { duration: 350, easing: "ease-out" });
    return row;
  }

  function drawPhones() {
    if (phones.length === 1) selected = phones[0].id;                       // only one: choose it
    else if (!phones.some((p) => p.id === selected)) selected = (phones.find((p) => p.chosen) || {}).id || "";
    for (const [id, row] of rows) if (!phones.some((p) => p.id === id)) { row.remove(); rows.delete(id); }
    const want = [];
    for (const [title, kinds] of GROUPS) {
      const set = phones.filter((p) => kinds.includes(p.kind))
        .sort((a, b) => isLive(b) - isLive(a) || a.name.localeCompare(b.name) || a.id.localeCompare(b.id));
      if (!set.length) continue;
      let head = list.querySelector(`h5[data-g="${title}"]`);
      if (!head) { head = document.createElement("h5"); head.dataset.g = title; head.innerHTML = "<span></span><span></span>"; }
      head.firstChild.textContent = title; head.lastChild.textContent = set.length;
      want.push(head);
      for (const p of set) {
        let row = rows.get(p.id);
        if (!row) rows.set(p.id, (row = makeRow(p.id)));
        row.classList.toggle("live", isLive(p)); row.classList.toggle("off", !!p.off); row.classList.toggle("open", p.id === open_);
        row.querySelector(".row").setAttribute("aria-expanded", p.id === open_);
        face(row.querySelector(".av i"), p);
        row.querySelector(".who span").textContent = p.name;
        row.querySelector(".who small").textContent = `${typeOf(p)}, ${stateOf(p).toLowerCase()}${p.battery == null ? "" : `, ${p.battery}%`}`;
        row.querySelector(".link").textContent = p.off ? "Connect" : "Disconnect";
        want.push(row);
      }
    }
    want.forEach((el, n) => { if (list.children[n] !== el) list.insertBefore(el, list.children[n] || null); });
    while (list.children.length > want.length) list.lastChild.remove();
    const live = phones.filter(isLive).length;
    card.querySelector("em").textContent = phones.length ? `${live} of ${phones.length} connected` : "";
    card.querySelector("p").textContent = phones.length ? "" : "No devices paired yet.";
    drawFind();
    if (near.classList.contains("open") && !near.classList.contains("scanning")) drawNear();
  }

  /* nearby: paired devices that answered on this Wi-Fi in the last few seconds */
  const near = document.createElement("div");
  near.id = "phNear";
  near.innerHTML = `<div role="dialog" aria-modal="true" aria-label="Nearby devices"><h3>Nearby devices</h3><div class="pulse"><span class="sweep"></span><span class="core"><svg viewBox="0 0 24 24" aria-hidden="true"><rect x="5" y="5" width="14" height="10" rx="1.5"/><path d="M3 19h18"/></svg></span></div><p role="status"></p><div class="track"><b></b></div><div class="pct" aria-hidden="true"></div><ul></ul><div class="foot"><button class="pill shut">Close</button><button class="pill again">Scan again</button></div></div>`;
  document.body.append(near);
  let scanTimer = 0, scanStep = 0;
  const SCAN_MS = 7000;
  function drawNear() {
    near.querySelector(".shut").textContent = "Close";
    const found = phones.filter((p) => p.near && !p.off), ul = near.querySelector("ul"), key = JSON.stringify(found.map((p) => [p.id, p.pic]));
    near.querySelector("p").textContent = found.length ? `${found.length} paired ${found.length === 1 ? "device is" : "devices are"} nearby`
      : "No paired devices nearby. Open JARVIS on a device on the same Wi-Fi, then scan again.";
    if (ul.dataset.key === key) return;
    ul.dataset.key = key;
    ul.replaceChildren(...found.map((p) => {
      const li = document.createElement("li");
      li.innerHTML = '<span class="av"></span><span class="t"><span></span><small></small></span>';
      face(li.firstChild, p);
      li.querySelector(".t span").textContent = p.name; li.querySelector("small").textContent = typeOf(p);
      return li;
    }));
  }
  function scan() {
    clearTimeout(scanTimer); near.classList.add("open", "scanning");
    near.querySelector(".shut").textContent = "Cancel";
    near.querySelector("ul").replaceChildren(); near.querySelector("ul").dataset.key = "";
    clearInterval(scanStep);
    const started = Date.now(), tick = () => {
      const part = Math.min(1, (Date.now() - started) / SCAN_MS);
      near.querySelector("p").textContent = part < 0.3 ? "Searching your Wi-Fi network…" : part < 0.7 ? "Waiting for devices to reply…" : "Checking paired devices…";
      near.querySelector(".pct").textContent = `${Math.round(part * 100)}%`;
      near.querySelector(".track b").style.transform = `scaleX(${part})`;
    };
    tick(); scanStep = setInterval(tick, 100);
    scanTimer = setTimeout(async () => { const ok = await watch(); clearInterval(scanStep); near.classList.remove("scanning");
      if (ok) drawNear(); else near.querySelector("p").textContent = "Can’t read devices. Reopen JARVIS."; }, SCAN_MS);
  }
  const shutNear = () => { clearTimeout(scanTimer); clearInterval(scanStep); near.classList.remove("open", "scanning"); };
  card.querySelector(".scan").onclick = () => { scan(); near.querySelector(".shut").focus(); };
  near.querySelector(".again").onclick = scan;
  near.querySelector(".shut").onclick = shutNear;
  near.onclick = (e) => { if (e.target === near) shutNear(); };
  addEventListener("keydown", (e) => { if (e.key === "Escape") shutNear(); });

  const file = card.querySelector("input[type=file]");
  file.onchange = async () => {
    if (!file.files[0] || !selected) return;
    const img = await createImageBitmap(file.files[0]), s = Math.min(img.width, img.height), out = document.createElement("canvas");
    out.width = out.height = 128;
    out.getContext("2d").drawImage(img, (img.width - s) / 2, (img.height - s) / 2, s, s, 0, 0, 128, 128);
    await api("/api/devices", { picFor: selected, pic: out.toDataURL("image/jpeg", 0.8) });
    file.value = ""; watch();
  };

  const find = document.createElement("div");
  find.id = "phFind";
  find.innerHTML = `<div role="dialog" aria-label="Find my phone"><h3></h3><dl></dl><div class="where"><p></p><button class="pill maps">Open in Maps</button></div>
    <button class="pill ring">Ring</button><button class="pill stop">Stop ringing</button><button class="pill shut">Close</button>
    <input placeholder="Message, text or link to send" maxlength="1000"><div class="acts"></div><p class="note" role="status"></p></div>`;
  document.body.append(find);
  const f = (s) => find.querySelector(s);
  const ago = (t) => {
    if (!t) return "Not yet";
    const s = Math.max(0, Date.now() / 1000 - t);
    return s < 60 ? "Just now" : s < 3600 ? `${Math.floor(s / 60)} min ago` : s < 86400 ? `${Math.floor(s / 3600)} h ago` : new Date(t * 1000).toLocaleDateString();
  };
  function drawFind() {
    const p = phones.find((x) => x.id === selected);
    if (!p) return void (find.style.display = "none");
    f("h3").textContent = `Find ${p.name}`;
    f("dl").replaceChildren(...[["Status", stateOf(p)], ["Battery", p.battery == null ? "Unknown" : `${p.battery}%`], ["Last seen", ago(p.seen)]]
      .flatMap(([k, v]) => [["dt", k], ["dd", v]].map(([tag, text]) => Object.assign(document.createElement(tag), { textContent: text }))));
    const l = p.loc;
    f(".where p").textContent = l ? `Last known location: ${l.lat.toFixed(5)}, ${l.lon.toFixed(5)} · ${ago(l.time)}${l.accuracy ? ` · within ${l.accuracy} m` : ""}`
      : "No location yet. The Android app needs an update to send it.";
    f(".maps").disabled = !l;
    f(".maps").onclick = () => window.open(`https://www.google.com/maps?q=${l.lat},${l.lon}`, "_blank", "noopener");
  }
  f(".shut").onclick = () => (find.style.display = "none");
  addEventListener("keydown", (e) => { if (e.key === "Escape") find.style.display = "none"; });
  for (const [cls, a] of [[".ring", "ring"], [".stop", "stop"]]) f(cls).onclick = async () => {
    try { await api("/api/phone_send", { to: selected, a, text: "" }); f(".note").textContent = "Request sent. The phone app must be running to respond."; }
    catch { f(".note").textContent = "Could not send. Reopen JARVIS and try again."; }
  };

  for (const [label, a] of [["Send message", "notify"], ["Copy to phone", "clipboard"], ["Open link", "link"]]) {
    pill(label, async () => {
      const text = f("input").value.trim();
      if (!text) return f("input").focus();
      try { await api("/api/phone_send", { to: selected, a, text }); f(".note").textContent = "Request sent. The phone app must be running to respond."; }
      catch { f(".note").textContent = "Could not send. Reopen JARVIS and try again."; }
    }, f(".acts"));
  }

  /* the phone's screen, shown inside JARVIS in a phone-shaped frame (view only) */
  function phoneFrame() {
    document.getElementById("phoneFrame")?.remove();
    const back = document.createElement("div"), phone = document.createElement("div"), view = document.createElement("iframe"), close = document.createElement("button");
    back.id = "phoneFrame";
    back.style.cssText = "position:fixed;inset:0;z-index:99999;background:#000c;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:14px";
    phone.style.cssText = "height:min(80vh,720px);aspect-ratio:9/19;border:10px solid #15171c;border-radius:38px;overflow:hidden;box-shadow:0 0 0 2px #555,0 24px 60px #000";
    view.src = "http://127.0.0.1:8765/phone/view";
    view.title = "Phone screen";
    view.style.cssText = "width:100%;height:100%;border:0;background:#000";
    close.textContent = "Close";
    close.style.cssText = "padding:9px 26px;border-radius:99px;border:1px solid #777;background:#15171c;color:#fff;cursor:pointer";
    close.onclick = () => back.remove();
    phone.append(view); back.append(phone, close); document.body.append(back);
  }

  pill("View screen", async () => {
    await api("/api/phone_send", { to: selected, a: "screen", text: "" });
    phoneFrame();
    f(".note").textContent = "Tap the notification on your phone to start sharing.";
  }, f(".acts"));

  addClose(box.querySelector(".panel"), () => hide());
  addClose(near.firstElementChild, shutNear);
  addClose(find.firstElementChild, () => (find.style.display = "none"));

  async function watch() {
    try { const all = (await api("/api/devices")).phones; drawAsk(all); phones = all.filter((p) => p.accepted); drawPhones(); return true; }
    catch { card.querySelector("p").textContent = "Can't read devices. Reopen JARVIS."; return false; }
  }

  async function refresh() {
    const wantQr = ticks++ % 10 === 0;          // the code expires, so redraw it every 20 seconds
    try {
      const r = await api("/api/devices", wantQr ? { qr: 1 } : {});
      drawAsk(r.phones); phones = r.phones.filter((p) => p.accepted); drawPhones();
      if (wantQr) {
        if (r.qr) q(".qr").innerHTML = r.qr;
        else q(".qr").textContent = "QR unavailable. Run install_remote.bat, then reopen JARVIS.";
        q("code").textContent = `${r.address}:8765  ·  ${r.passkey}`;
      }
      if (before !== null && r.paired > before) {
        q(".status").textContent = "Phone connected ✓";
        if (document.body.classList.contains("setup")) setTimeout(hide, 1600);
      }
      else if (!q(".status").textContent) q(".status").textContent = "Waiting for your phone…";
      before = r.paired;
    } catch { q(".status").textContent = "Link lost. Reopen JARVIS."; }
  }

  function show() {
    if (!introDone) return;
    later = "";
    clearInterval(timer); ticks = 0; before = null; q(".status").textContent = "";
    box.classList.add("open"); refresh(); timer = setInterval(refresh, 2000);
  }
  function hide() {
    const was = box.classList.contains("open");
    box.classList.remove("open"); clearInterval(timer);
    if (was) setTimeout(() => window.revealHome(), 300);      // first launch: the home screen comes in now
  }

  open.onclick = show;
  getApp.onclick = () => showApp();
  window.showMobileApp = () => showApp();
  card.querySelector(".new").onclick = show;
  q(".closer").onclick = hide;
  box.onclick = (e) => { if (e.target === box) hide(); };
  addEventListener("keydown", (e) => {
    if (e.key === "F8") { e.preventDefault(); box.classList.contains("open") ? hide() : show(); }
    else if (e.key === "Escape") hide();
  });
  Promise.all([watch(), intro, window.jarvisAccount]).then(([ok]) => { if (ok && !phones.length) show(); else window.revealHome(); });   // open by itself only when nothing is saved
  setInterval(watch, 4000);
  loadProfile(); setInterval(loadProfile, 5000);        // follows profile picture changes

  /* "Phone" lives in the main toolbar: ask the phone to share, and show it in the frame */
  const quick = document.createElement("button"), pick = document.createElement("div");
  quick.type = "button";
  quick.className = "key";
  quick.dataset.k = "phone";
  quick.title = "See your phone's screen";
  quick.setAttribute("aria-haspopup", "true");
  quick.setAttribute("aria-expanded", "false");
  quick.innerHTML = '<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="7" y="2.5" width="10" height="19" rx="2.5"/><path d="M11 18.5h2"/></svg><span>Phone</span>';
  pick.id = "phonePick";
  pick.hidden = true;
  pick.setAttribute("role", "status");
  const look = document.createElement("style");
  look.textContent = `
    .center .key[data-k=phone]:focus-visible{outline:2px solid var(--txt);outline-offset:1px}
    .center .key[data-k=phone][aria-expanded=true]{background:var(--bg2);color:var(--txt)}
    #phonePick{position:fixed;z-index:900;box-sizing:border-box;width:15rem;padding:.4rem;display:flex;flex-direction:column;gap:2px;
      background:var(--bg1);color:var(--txt);border:1px solid var(--line2);border-radius:14px;box-shadow:0 14px 36px #0006;font-size:.86rem}
    #phonePick[hidden]{display:none}
    #phonePick p{margin:0;padding:.5rem .65rem;line-height:1.4}
    #phonePick button{font:inherit;color:inherit;text-align:left;padding:.6rem .65rem;border:0;border-radius:9px;background:none;cursor:pointer}
    #phonePick button:hover,#phonePick button:focus-visible{background:var(--bg2)}`;
  let fade = 0;
  const shut = () => { clearTimeout(fade); pick.hidden = true; quick.setAttribute("aria-expanded", "false"); };
  const menu = (title, items = []) => {                 // a small menu that sits right above the button
    clearTimeout(fade);
    pick.replaceChildren(Object.assign(document.createElement("p"), { textContent: title }), ...items);
    pick.hidden = false;
    quick.setAttribute("aria-expanded", "true");
    const r = quick.getBoundingClientRect();
    pick.style.left = `${Math.max(8, Math.min(innerWidth - pick.offsetWidth - 8, r.left + r.width / 2 - pick.offsetWidth / 2))}px`;
    pick.style.top = `${Math.max(8, r.top - pick.offsetHeight - 10)}px`;
  };
  const say = (text) => { menu(text); fade = setTimeout(shut, 3500); };
  const share = async (id) => {
    shut();
    try { await api("/api/phone_send", { to: id, a: "screen", text: "" }); phoneFrame(); }
    catch { say("Could not reach the phone."); }
  };
  quick.onclick = async () => {
    if (!pick.hidden) return shut();
    try {
      const list = (await api("/api/devices")).phones.filter((p) => p.accepted);
      if (!list.length) return say("No paired phone yet.");
      if (list.length === 1) return share(list[0].id);
      menu("Which phone?", list.map((p) => Object.assign(document.createElement("button"), { type: "button", textContent: p.name, onclick: () => share(p.id) })));
    } catch { say("Could not check your phones."); }
  };
  addEventListener("click", (e) => { if (!pick.contains(e.target) && !quick.contains(e.target)) shut(); });
  addEventListener("keydown", (e) => { if (e.key === "Escape") shut(); });
  addEventListener("resize", shut);
  intro.then(() => {
    document.head.append(look);
    const dock = document.querySelector(".keys");
    dock.insertBefore(quick, dock.querySelector("[data-k=ai]"));
    document.body.append(pick);
  });
})();
