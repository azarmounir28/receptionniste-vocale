// The voice engine shared by the customer page (app.js), the desktop bubble (bubble.js) and the phone (telephone.js).
// It owns the microphone, the end-of-sentence detection, one conversation turn and the spoken reply.
// The page only draws: it is told what happens through the "on..." functions.
const MIC_ERRORS = {
  NotFoundError: "Aucun micro trouvé. Branchez ou connectez vos écouteurs, puis réessayez. Vous pouvez aussi écrire.",
  NotAllowedError: "Le micro est bloqué. Cliquez sur le cadenas près de l'adresse, autorisez le micro, puis réessayez.",
  NotReadableError: "Ce micro ne s'ouvre pas. Choisissez celui de vos écouteurs dans la liste « Micro », puis réessayez.",
  OverconstrainedError: "Ce micro n'est plus disponible. Choisissez-en un autre avec « Micro ».",
};
const newId = () => crypto.randomUUID ? crypto.randomUUID() : String(Math.random()).slice(2);
export let session = newId();                             // the memory of the conversation is attached to this number
export function forgetConversation() { session = newId(); }

export function createVoice(on) {
  const player = new Audio(), replies = {};
  let state = "idle", level = 0, turnId = 0;
  let ctx, analyser, bins, stream, source, node, releaseTimer, late, wanted = "";
  let chunks = [], heardVoice = false, voiced = 0, quietSince = 0, startedAt = 0, noise = 0, peak = 0;
  let playing = 0, current = null, aside = null;          // phone: the sentence being played
  const sounds = new Map();
  let sleeper = null;                                     // receives the sound while nobody is talking to us (wake word)

  function setState(next, message) { state = next; on.state(next, message); }
  function unlock() {                                     // browsers allow sound only after a click
    if (!ctx) {
      ctx = new AudioContext();
      analyser = ctx.createAnalyser(); analyser.fftSize = 512; bins = new Uint8Array(analyser.fftSize);
      ctx.createMediaElementSource(player).connect(analyser); analyser.connect(ctx.destination);
    }
    if (ctx.state !== "running") ctx.resume();            // an iPhone also says "interrupted", after a real call
  }

  // ---------------------------------------------------------- microphone
  async function openMic() {
    clearTimeout(releaseTimer);
    if (stream && stream.active && stream.wanted === wanted) return;
    closeMic();
    if (!navigator.mediaDevices) throw new DOMException("", "NotFoundError");
    let problem;
    // Some Bluetooth earbuds refuse to start at first, or refuse the browser's sound clean-up: try again without it
    for (const cleanUp of [true, false]) {
      try { return await useMic(wanted, cleanUp); }
      catch (error) { problem = error; if (!["NotReadableError", "AbortError"].includes(error.name)) throw error; }
      await new Promise(done => setTimeout(done, 500));
    }
    if (!wanted) for (const mic of await mics()) {        // then every other microphone
      try { await useMic(mic.id, true); wanted = stream.wanted = mic.id; on.mics(await mics(), wanted); return; } catch { /* next one */ }
    }
    on.mics(await mics(), wanted);
    throw problem;
  }
  async function useMic(id, cleanUp) {
    const audio = { echoCancellation: cleanUp, noiseSuppression: cleanUp, autoGainControl: cleanUp };
    if (id) audio.deviceId = { exact: id };
    const opened = await navigator.mediaDevices.getUserMedia({ audio });
    unlock();
    if (!ctx.recorderReady) { await ctx.audioWorklet.addModule("/web/recorder.js"); ctx.recorderReady = true; }
    stream = opened; stream.wanted = id;
    source = ctx.createMediaStreamSource(stream);
    node = new AudioWorkletNode(ctx, "recorder");
    node.port.onmessage = e => state === "listening" ? onSamples(e.data) : sleeper && sleeper(e.data, ctx.sampleRate);
    source.connect(node);
    stream.getAudioTracks()[0].addEventListener("ended", () => { closeMic(); on.lost && on.lost(); });   // earbuds switched off
    on.mics(await mics(), wanted);
  }
  function closeMic() {
    clearTimeout(releaseTimer);
    if (node) { node.port.onmessage = null; source.disconnect(); node.disconnect(); node = null; }
    if (stream) stream.getTracks().forEach(t => t.stop());
    stream = null;
  }
  async function mics() {
    return (await navigator.mediaDevices.enumerateDevices())
      .filter(d => d.kind === "audioinput" && d.deviceId && !["default", "communications"].includes(d.deviceId))
      .map(d => ({ id: d.deviceId, name: d.label || "Micro" }));
  }
  const explain = error => MIC_ERRORS[error.name] || "Le micro ne démarre pas. Réessayez, ou écrivez votre demande.";

  // ---------------------------------------------------------- listening
  async function listen() {
    unlock(); hush();
    setState("listening", "J'ouvre le micro…");
    try { await openMic(); }
    catch (error) { closeMic(); setState("idle", explain(error)); return; }
    chunks = []; heardVoice = false; voiced = 0; quietSince = 0; noise = 0; peak = 0; startedAt = performance.now();
    setState("listening");
  }
  // Voice activity detection: the noise of the room sets the threshold, 1.3 s of silence ends the sentence
  function onSamples(samples) {
    if (!startedAt) return;
    chunks.push(samples);
    let sum = 0;
    for (const x of samples) { sum += x * x; const a = Math.abs(x); if (a > peak) peak = a; }
    const rms = Math.sqrt(sum / samples.length), now = performance.now(), age = now - startedAt;
    level = Math.max(level * 0.9, Math.min(1, rms * 9));
    if (age < 350) { noise = Math.max(noise, rms); return; }
    noise = Math.min(noise, rms) * 0.98 + rms * 0.02;
    if (rms > Math.max(0.010, Math.min(noise * 3, 0.05))) { quietSince = 0; if (++voiced > 25) heardVoice = true; }
    else { voiced = Math.max(0, voiced - 1); quietSince ||= now; }
    if (heardVoice && quietSince && now - quietSince > 1300) finish();
    else if (!heardVoice && age > 8000) nothingHeard();
    else if (age > 45000) finish();
  }
  function stopRecording() {
    startedAt = 0; clearTimeout(releaseTimer);
    if (!sleeper && !on.keepMic) releaseTimer = setTimeout(closeMic, 60000);       // Bluetooth earbuds go back to normal sound quality
  }
  function nothingHeard() {
    stopRecording();
    if (sleeper) return setState("idle", "sleep");
    if (on.silence) { setState("idle"); return on.silence(peak); }
    closeMic();
    if (peak < 0.002) { mics().then(list => on.mics(list, wanted, true)); setState("idle", "Je n'entends rien avec ce micro. Parlez plus près, ou choisissez vos écouteurs dans la liste « Micro »."); }
    else setState("idle", "Je ne vous ai pas entendu. Rapprochez-vous du micro et réessayez.");
  }
  function finish() {
    if (state !== "listening" || !startedAt) return;
    const recorded = chunks; stopRecording();
    if (!heardVoice && peak < 0.02) return nothingHeard();
    send({ audio: wav(recorded, ctx.sampleRate) });
  }

  // ---------------------------------------------------------- one turn
  async function send({ text, audio }) {
    if (state === "thinking") return;
    if (state === "listening") stopRecording();
    hush();
    const mine = ++turnId, body = new FormData();
    for (const [k, v] of Object.entries(on.fields())) if (v) body.set(k, v);
    if (text) body.set("text", text);
    if (audio) body.set("audio", audio, "question.wav");
    const line = on.asked({ text, audio });
    setState("thinking");
    let turn;
    try { turn = await (await fetch("/api/turn", { method: "POST", body })).json(); }
    catch { turn = { error: "L'assistant est arrêté. Relancez-le, puis réessayez." }; }
    if (mine !== turnId) return;
    if (aside) await aside;                               // "Un instant, je regarde" is not cut in the middle
    if (mine !== turnId) return;
    on.answered(turn, line);
    if (turn.error) return setState("idle");
    replies[turn.id] = { text: turn.reply, lang: turn.reply_language, pieces: turn.pieces };
    speak(turn.id, true);
  }
  function forget() { turnId++; hush(); setState("idle"); }

  // ---------------------------------------------------------- the spoken reply
  async function speak(id, first) {
    hush(); unlock();
    setState("speaking");
    if (on.sentences) return playSentences(id, replies[id].pieces, () => spoken(first));
    late = setTimeout(() => computerVoice(id, first), 3500);
    player.src = "/api/speech/" + id;
    player.dataset.first = first ? "1" : "";
    try { await player.play(); }
    catch (error) { if (error.name !== "AbortError" && player.hasAttribute("src")) setState("idle", "La voix n'est pas disponible. La réponse est écrite."); }
  }
  // On a slow line the voice of the computer itself takes over, so the customer is never left waiting
  function computerVoice(id, first) {
    const reply = replies[id], own = reply && speechSynthesis.getVoices().find(v => v.localService && v.lang.startsWith(reply.lang));
    if (!own || state !== "speaking") return;
    player.pause(); player.removeAttribute("src");
    const words = new SpeechSynthesisUtterance(reply.text);
    words.voice = own; words.lang = own.lang;
    words.onend = () => { if (state === "speaking") spoken(first); };
    speechSynthesis.speak(words);
  }
  // On a phone: one complete sentence after the other, through the sound opened by the first tap.
  // The next sentence is made while the current one is played.
  function sound(id, n) {
    const key = id + "/" + n;
    if (!sounds.has(key)) {
      const made = fetch("/api/speech/" + key).then(r => r.ok ? r.arrayBuffer() : Promise.reject(r.status)).then(data => ctx.decodeAudioData(data));
      made.catch(() => sounds.delete(key)); sounds.set(key, made);
      if (sounds.size > 24) sounds.delete(sounds.keys().next().value);
    }
    return sounds.get(key);
  }
  async function playSentences(id, count, after) {
    const mine = ++playing;
    let heard = 0;
    for (let n = 0; n < count; n++) {
      const ready = sound(id, n);
      if (n + 1 < count) sound(id, n + 1);
      let buffer;
      try { buffer = await ready; } catch { continue; }
      if (mine !== playing) return;
      await new Promise(done => {
        current = ctx.createBufferSource(); current.buffer = buffer; current.connect(analyser);
        current.onended = done; current.start(); heard++;
      });
      if (mine !== playing) return;
    }
    if (!heard) on.mute && on.mute();
    after && after();
  }
  function hush() { playing++; if (current) { try { current.stop(); } catch { /* already finished */ } current = null; }
    clearTimeout(late); window.speechSynthesis?.cancel(); player.pause(); player.removeAttribute("src"); }
  function spoken(first) { setState("idle"); if (first && on.handsFree()) listen(); }
  player.addEventListener("playing", () => clearTimeout(late));
  player.addEventListener("ended", () => spoken(player.dataset.first));
  window.speechSynthesis?.getVoices();                    // some browsers load the list only when asked

  return {
    get state() { return state; }, get wanted() { return wanted; },
    listen, send, speak, hush, unlock, forget, openMic, closeMic, mics, explain,
    // Phone call: a sentence said by the assistant itself (pick up, hang up), and the one that fills the wait
    say(id, after) { hush(); unlock(); setState("speaking"); playSentences(id, 1, () => { setState("idle"); after && after(); }); },
    prepare(...ids) { unlock(); ids.forEach(id => sound(id, 0)); },
    meanwhile(id) { if (state === "thinking") aside = playSentences(id, 1).finally(() => { aside = null; }); },
    get stream() { return stream; }, get context() { return ctx; },
    chooseMic(id) { wanted = id; closeMic(); },
    // One button for everything: talk, finish the sentence, or cut the reply and talk (barge-in)
    press() { if (state === "listening") finish(); else if (state === "speaking") { hush(); listen(); } else if (state === "idle") listen(); },
    // Wake word: the microphone stays open and its sound is given to this function while we are not listening
    async sleepWith(listener) { sleeper = listener; if (listener) await openMic(); else closeMic(); },
    // How loud the current voice is, from 0 to 1, for the drawings
    level(now) {
      if (state === "speaking" && analyser && !speechSynthesis.speaking) {
        analyser.getByteTimeDomainData(bins);
        let sum = 0; for (const b of bins) sum += ((b - 128) / 128) ** 2;
        level = Math.min(1, Math.sqrt(sum / bins.length) * 4);
      } else if (state === "speaking") level = 0.3 + 0.2 * Math.sin(now / 120) * Math.sin(now / 310);
      else if (state !== "listening") level = state === "thinking" ? 0.16 + 0.08 * Math.sin(now / 260) : 0;
      return level;
    },
  };
}

function wav(parts, rate) {                               // 16 kHz mono WAV: small, and read by every speech engine
  const all = new Float32Array(parts.reduce((n, p) => n + p.length, 0));
  let at = 0; for (const p of parts) { all.set(p, at); at += p.length; }
  const step = rate / 16000, n = Math.floor(all.length / step), out = new DataView(new ArrayBuffer(44 + n * 2));
  const str = (o, s) => [...s].forEach((c, i) => out.setUint8(o + i, c.charCodeAt(0)));
  str(0, "RIFF"); out.setUint32(4, 36 + n * 2, true); str(8, "WAVEfmt "); out.setUint32(16, 16, true);
  out.setUint16(20, 1, true); out.setUint16(22, 1, true); out.setUint32(24, 16000, true); out.setUint32(28, 32000, true);
  out.setUint16(32, 2, true); out.setUint16(34, 16, true); str(36, "data"); out.setUint32(40, n * 2, true);
  for (let i = 0; i < n; i++) {
    const from = Math.floor(i * step), to = Math.max(from + 1, Math.floor((i + 1) * step));
    let sum = 0; for (let j = from; j < to; j++) sum += all[j];
    out.setInt16(44 + i * 2, Math.max(-1, Math.min(1, sum / (to - from))) * 32767, true);
  }
  return new Blob([out], { type: "audio/wav" });
}

// ------------------------------------------------------------ small helpers for both pages
// French typography: curly apostrophes, no line break before ? ! : ;
export const nice = t => String(t).replace(/'/g, "\u2019").replace(/ ([?!:;»])/g, "\u00a0$1").replace(/« /g, "«\u00a0");
export function el(tag, attrs, ...children) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) k.startsWith("on") ? node.addEventListener(k.slice(2), v) : node.setAttribute(k, v);
  node.append(...children.filter(c => c != null && c !== false && c !== "").map(c => c.nodeType ? c : nice(c)));
  return node;
}
export function slip(r) {
  const lead = { "rendez-vous": "Rendez-vous réservé", demande: "Demande transmise", humain: "Une personne va vous répondre" }[r.kind];
  const when = r.date && new Date(r.date + "T12:00").toLocaleDateString("fr-FR", { weekday: "long", day: "numeric", month: "long" }) + " à " + r.time.replace(":00", " h");
  return el("div", { class: "slip" }, el("b", {}, lead), el("span", {}, r.title), when && el("span", {}, when), r.name && el("span", {}, r.name),
    el("span", { class: "num" }, "Référence " + r.id));
}
export function micOptions(list, current) {
  return [el("option", { value: "" }, "Micro par défaut de l'ordinateur"), ...list.map(m => el("option", { value: m.id, ...(m.id === current ? { selected: "" } : {}) }, m.name))];
}
