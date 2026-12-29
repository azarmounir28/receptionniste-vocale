// The phone page: choose a business, call it, and talk hands-free like on a real call.
// On an iPhone, "Partager" then "Sur l'écran d'accueil" turns it into an app.
import { createVoice, session, forgetConversation, el, nice, slip } from "/web/voice.js";
import { animate } from "/web/scenes.js";

const $ = id => document.getElementById(id);
const show = view => { document.body.dataset.view = view; };
const post = (url, data) => fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(data) });
const DOORS = ["avocats", "garage", "conciergerie"];
const GOODBYE = /au revoir|bonne (journée|soirée)|à bientôt|c'est tout|raccroche|good ?bye|bslama|بسلامة|مع السلامة/i;
let businesses = [], biz = null, hello = null, says = {}, calling = false, leaving = false, muted = false, silences = 0;
let since = 0, clock, filler, photo = null, kept = [], language = null, awake = null;      // language: of the last answer
const lines = () => says[language] || says[$("lang").value] || says.fr;

const STATUS = { listening: "À vous, je vous écoute.", thinking: "Un instant…", speaking: "Touchez pour me couper la parole." };
const voice = createVoice({
  sentences: true, keepMic: true,
  state(next, message) {
    document.body.dataset.state = next;
    $("orb").setAttribute("aria-label", { idle: "Parler", listening: "J'ai fini de parler", thinking: "Un instant", speaking: "Couper la parole" }[next]);
    if (!calling) return;
    if (next === "idle" && leaving) return setTimeout(() => calling && hangUp(), 500);       // both said goodbye
    $("status").textContent = nice(muted ? "Votre micro est coupé." : message && next === "listening" ? message : STATUS[next] || "Touchez pour parler.");
    if (message && next === "idle") tell(el("p", { class: "trouble" }, micHelp(message)));
  },
  mics() {},
  lost: () => { if (calling) hangUp("Le micro a été coupé."); },
  handsFree: () => calling && !leaving && !muted,
  // Eight seconds without a word: ask once if somebody is there, then hang up politely
  silence() {
    if (!calling || muted) return;
    const line = ++silences === 1 ? lines().there : lines().bye;
    voice.say(line.id, () => silences === 1 ? voice.listen() : hangUp());
    $("status").textContent = nice(line.text);
  },
  mute: () => calling && ($("status").textContent = nice("La voix n'est pas disponible. La réponse est écrite.")),
  fields: () => ({ business: biz.id, session: session + "-" + biz.id, language: $("lang").value || "auto", place: biz.places[0], photo }),
  asked({ text, audio }) {
    silences = 0;
    const line = el("p", { class: "said", dir: "auto" }, text || (audio ? "…" : "Photo envoyée"));
    tell(line);
    clearTimeout(filler);
    // Nobody likes a silent line: "one moment" in the language of the conversation, two soft notes while it is unknown
    filler = setTimeout(() => language ? voice.meanwhile(lines().wait.id) : notes(voice.context), 2300);
    return line;
  },
  answered(turn) {
    clearTimeout(filler); photo = null;
    if (turn.error) { tell(el("p", { class: "trouble" }, turn.error)); return; }
    if (turn.reply_language !== language) { language = turn.reply_language; voice.prepare(lines().wait.id); }
    leaving = GOODBYE.test(turn.heard) && turn.heard.length < 60;
    const slips = turn.requests.filter(r => r.kind !== "bloqué");
    kept.push(...slips);
    tell(el("p", { class: "said", dir: "auto" }, turn.heard, turn.gloss && el("small", { dir: "ltr" }, "En français : " + turn.gloss)),
      el("p", { class: "reply", dir: "auto" }, turn.reply), turn.source && el("p", { class: "source" }, "Source : " + turn.source), ...slips.map(slip));
  },
});
const tell = (...nodes) => { $("words").replaceChildren(...nodes.filter(Boolean)); $("words").scrollTop = 0; };
const micHelp = message => /cadenas/.test(message) ? "Le micro est bloqué. Fermez cette page, rouvrez-la et touchez « Autoriser » quand l'iPhone demande le micro. Vous pouvez aussi écrire." : message;

// ------------------------------------------------------------ the call
async function call(id) {
  biz = businesses.find(b => b.id === id); document.body.dataset.b = id;
  forgetConversation(); calling = true; leaving = muted = false; silences = 0; since = 0; kept = []; language = null; photo = null;
  $("who").textContent = biz.name; $("time").textContent = "Appel…"; $("mute").setAttribute("aria-pressed", "false"); writing(false);
  document.body.dataset.state = "idle"; $("status").textContent = nice("Ça sonne…"); tell(); show("call");
  document.querySelector("meta[name=theme-color]").content = getComputedStyle(document.body).getPropertyValue("--top");
  if (navigator.audioSession) navigator.audioSession.type = "play-and-record";       // iPhone: talk and listen, on the speaker
  voice.unlock();                                         // must happen during the tap
  const silent = ring(voice.context), started = performance.now();
  let trouble = null;
  try {
    const [answer] = await Promise.all([post("/api/call", { business: id }), voice.openMic().catch(error => { trouble = error; })]);
    if (!answer.ok) throw answer;
    ({ hello, lines: says } = await answer.json());
  } catch { silent(); return hangUp("La ligne ne répond pas. Vérifiez que l'assistant est allumé sur l'ordinateur."); }
  voice.prepare(hello.id);
  await new Promise(done => setTimeout(done, Math.max(0, 1500 - (performance.now() - started))));
  silent();
  if (!calling) return;
  since = Date.now(); tick(); clock = setInterval(tick, 1000);
  try { awake = await navigator.wakeLock?.request("screen"); } catch { /* the screen may go dark, nothing else */ }
  tell(el("p", { class: "reply" }, hello.text));
  voice.say(hello.id, () => {
    if (!trouble) return voice.listen();
    tell(el("p", { class: "trouble" }, micHelp(voice.explain(trouble)))); $("status").textContent = nice("Écrivez votre demande."); writing(true);
  });
}
function tick() { const s = Math.floor((Date.now() - since) / 1000); $("time").textContent = Math.floor(s / 60) + ":" + String(s % 60).padStart(2, "0"); }
function hangUp(reason) {
  const seconds = since ? Math.round((Date.now() - since) / 1000) : 0;
  calling = false; clearInterval(clock); clearTimeout(filler);
  voice.forget(); voice.closeMic(); awake?.release().catch(() => {}); awake = null;
  if (navigator.audioSession) navigator.audioSession.type = "auto";
  $("length").textContent = nice(reason || (seconds < 60 ? `${seconds} secondes` : `${Math.floor(seconds / 60)} min ${String(seconds % 60).padStart(2, "0")}`));
  $("kept").replaceChildren(...kept.map(slip));
  show("end");
}
// The ringing tone of a French line: 440 Hz, a second and a half, then a silence
function ring(ctx) {
  const tone = ctx.createOscillator(), volume = ctx.createGain(); let t = ctx.currentTime + 0.05;
  tone.frequency.value = 440; volume.gain.value = 0;
  for (let i = 0; i < 20; i++, t += 4) { volume.gain.setTargetAtTime(0.07, t, 0.01); volume.gain.setTargetAtTime(0, t + 1.3, 0.01); }
  tone.connect(volume).connect(ctx.destination); tone.start();
  return () => { try { tone.stop(); } catch { /* already stopped */ } };
}

function notes(ctx) {
  [[523, 0], [659, 0.22]].forEach(([pitch, wait]) => {
    const tone = ctx.createOscillator(), volume = ctx.createGain(), t = ctx.currentTime + wait;
    tone.frequency.value = pitch; volume.gain.setValueAtTime(0, t); volume.gain.linearRampToValueAtTime(0.06, t + 0.03); volume.gain.exponentialRampToValueAtTime(0.0001, t + 0.5);
    tone.connect(volume).connect(ctx.destination); tone.start(t); tone.stop(t + 0.55);
  });
}

// ------------------------------------------------------------ buttons of the call
$("orb").addEventListener("click", () => { if (muted) mute(false); voice.press(); });
$("hang").addEventListener("click", () => hangUp());
$("again").addEventListener("click", () => call(biz.id));
$("back").addEventListener("click", () => show("home"));
$("mute").addEventListener("click", () => mute(!muted));
function mute(on) {
  muted = on; $("mute").setAttribute("aria-pressed", on);
  voice.stream?.getAudioTracks().forEach(track => { track.enabled = !on; });
  if (on && voice.state === "listening") voice.forget(); else if (!on && voice.state === "idle") voice.listen();
  else $("status").textContent = nice(on ? "Votre micro est coupé." : STATUS[voice.state] || "");
}
function writing(open) { $("write").hidden = !open; $("pen").setAttribute("aria-expanded", open); if (open) $("text").focus(); else $("text").blur(); }
$("pen").addEventListener("click", () => writing($("write").hidden));
$("write").addEventListener("submit", event => {
  event.preventDefault(); const text = $("text").value.trim();
  if (text && voice.state !== "thinking") { $("text").value = ""; writing(false); voice.send({ text }); }
});
$("photo").addEventListener("change", async () => {
  const file = $("photo").files[0]; $("photo").value = "";
  if (!file || voice.state === "thinking") return;
  try { photo = await smaller(file); } catch { photo = file; }
  voice.send({});
});
// An iPhone photo weighs several megabytes: 1280 pixels are enough to read a warning light
async function smaller(file) {
  const image = await createImageBitmap(file), ratio = Math.min(1, 1280 / Math.max(image.width, image.height)), canvas = document.createElement("canvas");
  canvas.width = image.width * ratio; canvas.height = image.height * ratio;
  canvas.getContext("2d").drawImage(image, 0, 0, canvas.width, canvas.height);
  return new Promise(done => canvas.toBlob(blob => done(new File([blob], "photo.jpg", { type: "image/jpeg" })), "image/jpeg", 0.85));
}
// Coming back from another app: the sound of the page was stopped by the phone
document.addEventListener("visibilitychange", () => {
  if (document.hidden || !calling || !since) return;
  voice.unlock();
  if (!voice.stream?.active) hangUp("L'iPhone a coupé l'appel pendant que vous étiez ailleurs.");
  else if (voice.state === "listening") voice.listen();
});
// The keyboard of the phone covers the page: the call screen shrinks to what is left
window.visualViewport?.addEventListener("resize", () => { document.documentElement.style.setProperty("--view", visualViewport.height + "px"); scrollTo(0, 0); });
animate($("scene"), now => document.body.dataset.view === "call" && biz ? { business: biz.id, level: voice.level(now), button: $("orb") } : null);

// ------------------------------------------------------------ the way in
async function enter() {
  let answer;
  try { answer = await fetch("/api/businesses"); } catch { return gate("L'assistant ne répond pas. Est-il allumé sur l'ordinateur ?"); }
  if (answer.status === 401) {
    const scanned = new URLSearchParams(location.hash.slice(1)).get("cle");        // the QR code brings the access code with it
    if (scanned && !enter.tried) { enter.tried = true; if (await unlock(scanned)) return enter(); }
    return gate(enter.tried ? $("gateError").textContent : "");
  }
  const data = await answer.json(); businesses = data.businesses;
  $("lang").replaceChildren(...data.languages.map(l => el("option", { value: l.code }, l.code === "auto" ? "Langue : auto" : l.name.replace(/ \(.*/, ""))));
  $("home").replaceChildren(...DOORS.map(id => businesses.find(b => b.id === id)).map(b => {
    const door = el("button", { type: "button", "data-b": b.id, "aria-label": "Appeler " + b.name, onclick: () => call(b.id) },
      el("span", {}, el("b", {}, b.name), el("small", {}, b.sector + ", " + b.city)), el("i", {}));
    door.lastChild.innerHTML = '<svg viewBox="0 0 24 24" aria-hidden="true"><path class="full" d="M6.6 10.8a15 15 0 0 0 6.6 6.6l2.2-2.2c.3-.3.7-.4 1-.2 1.1.4 2.300.6 3.600.6.600 0 1 .4 1 1V20c0 .6-.4 1-1 1A17 17 0 0 1 3 4c0-.6.4-1 1-1h3.5c.6 0 1 .4 1 1 0 1.3.2 2.5.6 3.6.1.300 0 .7-.2 1z"/></svg>';
    return door;
  }));
  const app = navigator.standalone || matchMedia("(display-mode: standalone)").matches, iphone = /iPhone|iPad/.test(navigator.userAgent);
  $("install").hidden = app || !iphone; document.body.classList.toggle("asks", !$("install").hidden);
  show("home");
}
function gate(message = "") { $("gateError").textContent = nice(message); show("gate"); }
async function unlock(code) {
  const answer = await post("/api/access", { code });
  if (answer.ok) { history.replaceState(null, "", "#cle=" + encodeURIComponent(code)); return true; }      // kept in the icon of the app
  $("gateError").textContent = nice((await answer.json()).error); return false;
}
$("gate").addEventListener("submit", async event => { event.preventDefault(); enter.tried = true; if (await unlock($("code").value)) enter(); });
enter();
