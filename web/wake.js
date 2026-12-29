// Wake word: "Hey Jarvis", with the openWakeWord models, inside the page. No sound leaves the computer while it sleeps.
//
// openWakeWord is a chain of three small neural networks, run every 80 ms (1280 samples at 16 kHz):
//   1. sound           -> mel spectrogram   (32 frequency bands, one line every 10 ms)
//   2. 76 mel lines    -> embedding         (96 numbers that describe the speech, model by Google)
//   3. 16 embeddings   -> score from 0 to 1 (was it "Hey Jarvis"?)
import * as ort from "/web/ort/ort.wasm.min.mjs";
ort.env.wasm.wasmPaths = "/web/ort/";
ort.env.wasm.numThreads = 1;

const STEP = 1280, MEL_CONTEXT = 480, THRESHOLD = 0.5;
let models;

export async function loadWakeWord(onWake) {
  models ||= await Promise.all(["melspectrogram", "embedding_model", "hey_jarvis_v0.1"].map(n => ort.InferenceSession.create(`/web/wake/${n}.onnx`)));
  const [mel, embedding, word] = models;
  const run = async (model, data, dims) => (await model.run({ [model.inputNames[0]]: new ort.Tensor("float32", data, dims) }))[model.outputNames[0]].data;

  let sound = new Float32Array(MEL_CONTEXT + STEP), lines = new Float32Array(76 * 32).fill(1), marks = new Float32Array(16 * 96);
  let pending = [], from = 0, carry = 0, seen = 0, queue = Promise.resolve(), waiting = 0, deafUntil = 0;

  async function step(block) {
    sound.copyWithin(0, STEP); sound.set(block, MEL_CONTEXT);
    const fresh = (await run(mel, sound, [1, sound.length])).slice(-8 * 32).map(x => x / 10 + 2);
    lines.copyWithin(0, fresh.length); lines.set(fresh, lines.length - fresh.length);
    const mark = await run(embedding, lines, [1, 76, 32, 1]);
    marks.copyWithin(0, 96); marks.set(mark, 15 * 96);
    const [score] = await run(word, marks, [1, 16, 96]);
    if (++seen > 20 && score > THRESHOLD && performance.now() > deafUntil) {      // 20 steps: the memory is full
      deafUntil = performance.now() + 2000;
      seen = 0; marks.fill(0);                                                    // forget it, or it would wake up twice
      onWake(score);
    }
    return score;
  }
  // Receives the sound of the microphone, at any rate, in small pieces
  function hear(samples, rate) {
    const ratio = rate / 16000;
    for (; from < samples.length; from += ratio) {
      const i = Math.floor(from), a = i ? samples[i - 1] : carry;
      pending.push((a + (samples[i] - a) * (from - i)) * 32767);                  // the models expect 16-bit values
      if (pending.length === STEP) {
        const block = Float32Array.from(pending); pending = [];
        if (waiting < 6) { waiting++; queue = queue.then(() => step(block)).catch(() => {}).finally(() => waiting--); }   // too slow a computer: skip
      }
    }
    from -= samples.length; carry = samples[samples.length - 1];
  }
  hear.step = step;                                                               // used by the test
  return hear;
}
