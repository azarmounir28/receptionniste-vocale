// The desktop bubble. In the Rust program it floats above the other windows; in a browser it sits in the corner.
import { createVoice, session, el, nice, slip, micOptions } from "/web/voice.js";

const $ = id => document.getElementById(id);
const program = window.__TAURI_INTERNALS__;                // present only inside the Rust program
const call = (name, args) => program && program.invoke(name, args).catch(error => console.warn(name, error));
const remember = (key, value) => { try { return value === undefined ? localStorage.getItem(key) : localStorage.setItem(key, value); } catch { return null; } };
let businesses = [], biz, folding, asleep = null;

const STATUS = { listening: "Je vous écoute.", thinking: "Un instant…" };
const voice = createVoice({
  state(next, message) {
    document.body.dataset.state = next;
    $("orb").setAttribute("aria-label", { idle: "Parler", listening: "J'ai fini de parler", thinking: "Un instant", speaking: "Couper et parler" }[next]);
    if (message === "sleep") { say(el("p", { class: "status" }, "Je me rendors. Dites « Hey Jarvis » si besoin.")); return fold(2500); }
    else if (message || next === "listening") say(el("p", { class: next === "idle" ? "trouble" : "status" }, message || STATUS[next]));
    if (next === "idle") fold(message ? 20000 : 25000); else clearTimeout(folding);
  },
  mics(list, current, open) { $("mic").replaceChildren(...micOptions(list, current)); if (open || !list.length) $("mics").hidden = !list.length; },
  lost: () => { if (asleep) wake(false); },
  handsFree: () => !!asleep,                                // after a reply it listens again; silence sends it back to sleep
  fields: () => ({ business: biz.id, session: session + "-" + biz.id, language: "auto", place: biz.places[0] }),
  asked({ text }) { const line = el("p", { class: "said", dir: "auto" }, text || "…"); say(line, el("p", { class: "status" }, STATUS.thinking)); return line; },
  answered(turn) {
    if (turn.error) return say(el("p", { class: "trouble" }, turn.error));
    say(el("p", { class: "said", dir: "auto" }, turn.heard, turn.gloss && el("small", { dir: "ltr" }, "En français : " + turn.gloss)),
      el("p", { class: "reply", dir: "auto" }, turn.reply),
      el("div", { class: "under" }, el("span", {}, turn.source ? "Source : " + turn.source : ""), el("button", { type: "button", onclick: () => voice.speak(turn.id) }, "Réécouter")),
      ...turn.requests.filter(r => r.kind !== "bloqué").map(slip));
  },
});

// ------------------------------------------------------------ open, fold, size of the window
function say(...nodes) { open(); $("talk").replaceChildren(...nodes); $("talk").scrollTop = 0; }
function open() {
  clearTimeout(folding);
  if (!$("card").hidden) return;
  document.body.classList.add("open"); $("card").hidden = $("form").hidden = false;
  resize();
}
function fold(delay = 0) {
  clearTimeout(folding);
  folding = setTimeout(() => {
    if (voice.state !== "idle") return;
    if (delay && ($("app").matches(":hover") || $("text").value)) return fold(5000);        // still being read or written
    $("card").hidden = $("form").hidden = true; document.body.classList.remove("open"); resize();
  }, delay);
}
function resize() { const box = $("app").getBoundingClientRect(); call("fit", { width: Math.ceil(box.width), height: Math.ceil(box.height) }); }
new ResizeObserver(resize).observe($("app"));

function choose(id) {
  biz = businesses.find(b => b.id === id) || businesses[0];
  remember("business", biz.id);
  voice.forget();
  document.body.dataset.b = biz.id;
  $("switch").replaceChildren(...businesses.map(b => el("button", { type: "button", "aria-pressed": b.id === biz.id, onclick: () => choose(b.id) }, b.short)));
  say(el("p", { class: "status" }, biz.name), el("p", { class: "said" }, biz.invite));
  fold(12000);
}

// ------------------------------------------------------------ wake word
async function wake(on) {
  $("wake").checked = on; remember("wake", on ? "1" : "");
  if (!on) { asleep = null; voice.sleepWith(null); return; }
  try {
    say(el("p", { class: "status" }, "Je charge le réveil vocal…"));
    const { loadWakeWord } = await import("/web/wake.js");
    asleep = await loadWakeWord(() => { if (voice.state === "idle" || voice.state === "speaking") voice.listen(); });
    await voice.sleepWith(asleep);
    say(el("p", { class: "status" }, "Je dors. Dites « Hey Jarvis » pour me parler."), el("p", { class: "said" }, "Le son reste sur cet ordinateur tant que je dors."));
    fold(9000);
  } catch (error) { asleep = null; $("wake").checked = false; voice.sleepWith(null); say(el("p", { class: "trouble" }, voice.explain(error))); fold(20000); }
}

// ------------------------------------------------------------ controls
let press = null;
$("orb").addEventListener("pointerdown", e => { if (e.button === 0) press = [e.screenX, e.screenY]; });
$("orb").addEventListener("pointermove", e => {
  if (press && Math.hypot(e.screenX - press[0], e.screenY - press[1]) > 6) { press = null; $("orb").dataset.moved = "1"; call("drag"); }
});
$("orb").addEventListener("click", () => { press = null; if ($("orb").dataset.moved) return delete $("orb").dataset.moved; voice.press(); });
$("form").addEventListener("submit", e => { e.preventDefault(); voice.unlock(); const text = $("text").value.trim(); if (text && voice.state !== "thinking") { $("text").value = ""; voice.send({ text }); } });
$("close").addEventListener("click", () => { if (voice.state !== "idle") voice.forget(); fold(); });
$("wake").addEventListener("change", () => wake($("wake").checked));
$("mic").addEventListener("change", async () => { voice.chooseMic($("mic").value); if (asleep) wake(true); });
addEventListener("contextmenu", e => { if (program && !e.target.closest("#talk, input")) { e.preventDefault(); call("menu"); } });
addEventListener("keydown", e => { if (e.key === "Escape") { voice.forget(); fold(); } });
Object.assign(window, { talk: () => { open(); voice.press(); }, choose });      // called by the shortcut and the tray menu

// ------------------------------------------------------------ the drawing: a badge that moves with the voice
const canvas = $("scene"), g = canvas.getContext("2d"), still = matchMedia("(prefers-reduced-motion: reduce)");
let shown = 0, clock = 0, before = 0;
function draw(now) {
  const dt = Math.min(0.05, (now - before) / 1000), level = voice.level(now); before = now;
  shown += (level - shown) * (level > shown ? 0.35 : 0.12);
  if (!still.matches) clock += dt * (0.5 + shown * 2.4);
  const size = 132 * Math.min(2, devicePixelRatio || 1);
  if (canvas.width !== size) canvas.width = canvas.height = size;
  g.setTransform(size / 132, 0, 0, size / 132, 0, 0); g.clearRect(0, 0, 132, 132);
  const r = 43 + shown * 9, color = getComputedStyle(document.body).getPropertyValue("--panel");
  if (voice.state === "listening") { g.globalAlpha = 0.35; g.fillStyle = color; disc(r + 5 + shown * 7); g.globalAlpha = 1; }
  g.save(); g.shadowColor = "rgba(0,0,0,.38)"; g.shadowBlur = 9; g.shadowOffsetY = 3; g.fillStyle = color; disc(r); g.restore();
  g.save(); g.beginPath(); g.arc(66, 66, r, 0, 7); g.clip();
  biz && ({ garage: revCounter, avocats: ink, conciergerie: sea })[biz.id](r);
  g.restore();
  requestAnimationFrame(draw);
}
function disc(r) { g.beginPath(); g.arc(66, 66, r, 0, 7); g.fill(); }
function revCounter(r) {
  const from = Math.PI * 0.8, sweep = Math.PI * 1.4, n = 20, needle = from + sweep * Math.min(1, shown * 1.15), at = (t, d) => [66 + Math.cos(t) * d, 66 + Math.sin(t) * d];
  for (let i = 0; i <= n; i++) {
    const t = from + sweep * i / n, big = i % 4 === 0;
    g.strokeStyle = i > n * 0.8 ? "#c4231a" : "#1c1608"; g.lineWidth = big ? 3.4 : 1.8;
    g.beginPath(); g.moveTo(...at(t, r - 6)); g.lineTo(...at(t, r - (big ? 15 : 11))); g.stroke();
  }
  g.strokeStyle = "#c4231a"; g.lineWidth = 4; g.lineCap = "round"; g.beginPath(); g.moveTo(66, 66); g.lineTo(...at(needle, r - 12)); g.stroke(); g.lineCap = "butt";
  g.fillStyle = "#1c1608"; disc(7);
}
function ink(r) {
  g.strokeStyle = "#f6ebe6";
  for (let k = 0; k < 3; k++) {
    g.globalAlpha = [1, 0.5, 0.25][k]; g.lineWidth = [2.4, 1.5, 1.1][k]; g.beginPath();
    for (let x = 66 - r; x <= 66 + r; x += 2) {
      const d = (x - 66) / r, amp = (4 + shown * (30 - k * 6)) * Math.exp(-d * d * 2.4), y = 66 + Math.sin(x * 0.11 + clock * 2.4 + k * 0.9) * amp;
      x === 66 - r ? g.moveTo(x, y) : g.lineTo(x, y);
    }
    g.stroke();
  }
  g.globalAlpha = 1;
}
function sea(r) {
  g.fillStyle = "#ff8552"; g.beginPath(); g.arc(66, 58 - shown * 8, r * 0.42, 0, 7); g.fill();
  ["#1b8495", "#12677c", "#0c5268"].forEach((color, k) => {
    g.fillStyle = color; g.beginPath(); g.moveTo(66 - r, 66 + r);
    for (let x = 66 - r; x <= 66 + r + 2; x += 2) g.lineTo(x, 67 + k * 11 + Math.sin(x * (0.07 - k * 0.01) + clock * (1.3 + k * 0.4) + k * 2) * (2.6 + shown * (11 - k * 2)));
    g.lineTo(66 + r, 66 + r); g.fill();
  });
}

businesses = (await (await fetch("/api/businesses")).json()).businesses;
choose(remember("business"));
requestAnimationFrame(draw);
if (remember("wake")) wake(true);
