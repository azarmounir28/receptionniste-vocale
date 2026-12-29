// The customer page. The voice itself is in voice.js; this file draws the business and the conversation.
import { createVoice, session, forgetConversation, el, nice, slip, micOptions } from "/web/voice.js";
import { animate } from "/web/scenes.js";

const $ = id => document.getElementById(id);
let biz, photo = null;

const TEXT = {
  idle: "Appuyez, puis parlez normalement.",
  listening: "Je vous écoute. Un silence, et je réponds.",
  thinking: "Un instant…",
  speaking: "Appuyez pour m'interrompre.",
};
const voice = createVoice({
  state(next, message) {
    document.body.dataset.state = next;
    $("status").textContent = nice(message || TEXT[next]);
    $("talkLabel").textContent = { idle: "Parler", listening: "Terminé", thinking: "…", speaking: "Couper" }[next];
  },
  mics(list, current, open) { $("mic").replaceChildren(...micOptions(list, current)); if (open) showMics(true); },
  handsFree: () => $("handsfree").checked,
  fields: () => ({ business: biz.id, session: session + "-" + biz.id, language: $("language").value,
    place: biz.places.length ? $("place").value : "", photo }),
  asked({ text, audio }) {
    $("start").hidden = true;
    const me = el("div", { class: "me", dir: "auto" });
    if (photo) me.append(el("img", { src: URL.createObjectURL(photo), alt: "Photo envoyée" }));
    me.append(text || (audio ? "…" : "Photo envoyée"));
    const wait = el("p", { class: "wait" }, "Un instant…");
    $("thread").append(me, wait); bottom(); clearPhoto();
    return { me, wait, spoken: audio && !text };
  },
  answered(turn, { me, wait, spoken }) {
    wait.remove();
    if (turn.error) {
      if (spoken) me.remove();
      $("thread").append(el("div", { class: "reply trouble" }, el("p", {}, turn.error)));
      return bottom();
    }
    if (spoken) me.lastChild.replaceWith(turn.heard);
    if (turn.gloss) me.append(el("small", { dir: "ltr" }, "En français : " + turn.gloss));
    const under = el("div", { class: "under" });
    if (turn.source) under.append(el("span", {}, "Source : " + turn.source));
    under.append(el("button", { type: "button", class: "quiet", onclick: () => voice.speak(turn.id) }, "Réécouter"));
    $("thread").append(el("div", { class: "reply" }, el("p", { dir: "auto" }, turn.reply), under, ...turn.requests.filter(r => r.kind !== "bloqué").map(slip)));
    bottom();
  },
});
const bottom = () => { $("thread").scrollTop = $("thread").scrollHeight; if (innerWidth <= 860) $("form").scrollIntoView({ block: "end" }); };

// ------------------------------------------------------------ the business
async function start() {
  const data = await (await fetch("/api/businesses")).json();
  const id = location.pathname.slice(1);
  biz = data.businesses.find(b => b.id === id) || data.businesses[0];
  document.body.dataset.b = biz.id;
  document.title = biz.name;
  $("name").textContent = biz.name;
  $("where").textContent = `${biz.sector}, ${biz.city}`;
  $("headline").textContent = nice(biz.headline);
  $("invite").textContent = nice(biz.invite);
  $("photoHint").textContent = biz.photo_hint;
  document.querySelector(".attach").title = biz.photo_hint;
  $("facts").replaceChildren(...biz.facts.map(([k, v]) => el("div", {}, el("dt", {}, k), el("dd", {}, v))));
  $("examples").replaceChildren(...biz.examples.map(t =>
    el("li", {}, el("button", { type: "button", dir: "auto", onclick: () => voice.send({ text: t }) }, t))));
  $("switch").replaceChildren(...data.businesses.map(b =>
    el("a", { href: "/" + b.id, ...(b.id === biz.id ? { "aria-current": "page" } : {}) }, b.short)));
  $("language").replaceChildren(...data.languages.map(l =>
    el("option", { value: l.code }, l.code === "auto" ? "Automatique" : l.name)));
  if (biz.places.length) {
    $("placeBox").hidden = false;
    $("place").replaceChildren(...biz.places.map(p => el("option", {}, p)));
  }
  $("status").textContent = TEXT.idle;
  
}
// ------------------------------------------------------------ controls
$("talk").addEventListener("click", () => voice.press());
$("form").addEventListener("submit", e => {
  e.preventDefault(); voice.unlock();
  const text = $("text").value.trim();
  if (voice.state !== "thinking" && (text || photo)) { $("text").value = ""; voice.send({ text }); }
});
$("photo").addEventListener("change", () => {
  photo = $("photo").files[0] || null;
  $("photoBox").hidden = !photo;
  if (photo) $("photoView").src = URL.createObjectURL(photo);
});
function clearPhoto() { photo = null; $("photo").value = ""; $("photoBox").hidden = true; }
$("photoClear").addEventListener("click", clearPhoto);
function showMics(open) { $("micBox").hidden = !open; $("micButton").setAttribute("aria-expanded", open); }
$("micButton").addEventListener("click", async () => {
  showMics($("micBox").hidden);
  if (!$("micBox").hidden) try { await voice.openMic(); setTimeout(() => voice.state === "idle" && voice.closeMic(), 15000); }
  catch (error) { $("status").textContent = nice(voice.explain(error)); }
});
$("mic").addEventListener("change", () => voice.chooseMic($("mic").value));
$("reset").addEventListener("click", () => {              // a new customer: empty thread, empty memory
  voice.forget(); forgetConversation(); clearPhoto();
  $("thread").replaceChildren($("start")); $("start").hidden = false;
});
function theme(dark) {
  document.body.dataset.theme = dark ? "dark" : "light"; $("theme").textContent = dark ? "Clair" : "Sombre";
  try { localStorage.setItem("dark", dark ? "1" : ""); } catch { /* private window */ }
}
$("theme").addEventListener("click", () => theme(document.body.dataset.theme !== "dark"));
try { theme(!!localStorage.getItem("dark")); } catch { theme(false); }

animate($("scene"), now => biz && { business: biz.id, level: voice.level(now), button: $("talk") });
start();
