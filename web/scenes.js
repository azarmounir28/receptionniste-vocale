// The picture that follows the voice, shared by the customer page (app.js) and the phone page (telephone.js).
// Garage: a rev counter. Law firm: one line of ink. Concierge: the sea.
// "place(now)" says, for each frame, which business to draw, how loud the voice is and where the button is.
export function animate(canvas, place) {
  const still = matchMedia("(prefers-reduced-motion: reduce)");
  g = canvas.getContext("2d");
  let before = 0;
  requestAnimationFrame(function draw(now) {
    const dt = Math.min(0.05, (now - before) / 1000), what = place(now); before = now;
    requestAnimationFrame(draw);
    if (!what) return;                                    // nothing to show: no drawing, no battery used
    shown += (what.level - shown) * (what.level > shown ? 0.35 : 0.12);
    if (!still.matches) clock += dt * (0.5 + shown * 2.4);
    const box = canvas.getBoundingClientRect(), dpr = Math.min(2, devicePixelRatio || 1);
    const width = Math.round(box.width * dpr), height = Math.round(box.height * dpr);
    if (canvas.width !== width || canvas.height !== height) { canvas.width = width; canvas.height = height; }
    g.setTransform(dpr, 0, 0, dpr, 0, 0); g.clearRect(0, 0, box.width, box.height);
    const b = what.button.getBoundingClientRect(), x = b.left - box.left + b.width / 2, y = b.top - box.top + b.height / 2;
    ({ garage: revCounter, avocats: ink, conciergerie: sea })[what.business](box.width, box.height, x, y, b.width / 2);
  });
}
let g, shown = 0, clock = 0;
function revCounter(w, h, x, y, r) {
  const from = Math.PI * 0.8, sweep = Math.PI * 1.4, a = r + 16, n = 44, lit = shown * n;
  for (let i = 0; i <= n; i++) {
    const t = from + sweep * i / n, big = i % 4 === 0, red = i > n * 0.82;
    g.strokeStyle = red ? "#c4231a" : "#1c1608"; g.globalAlpha = i <= lit ? 1 : big ? 0.55 : 0.28;
    g.lineWidth = big ? 5 : 2.5;
    g.beginPath(); g.moveTo(x + Math.cos(t) * a, y + Math.sin(t) * a);
    g.lineTo(x + Math.cos(t) * (a + (big ? 20 : 12)), y + Math.sin(t) * (a + (big ? 20 : 12))); g.stroke();
  }
  g.globalAlpha = 1;
  const t = from + sweep * Math.min(1, shown);
  g.strokeStyle = "#c4231a"; g.lineWidth = 6; g.lineCap = "round";
  g.beginPath(); g.moveTo(x + Math.cos(t) * (r + 6), y + Math.sin(t) * (r + 6)); g.lineTo(x + Math.cos(t) * (a + 30), y + Math.sin(t) * (a + 30)); g.stroke();
  g.lineCap = "butt";
}
function ink(w, h, x, y, r) {
  g.strokeStyle = "#e9c9c4";
  for (let k = 0; k < 3; k++) {
    g.globalAlpha = [0.95, 0.4, 0.2][k]; g.lineWidth = [1.8, 1.1, 0.9][k];
    g.beginPath();
    for (let i = 0; i <= w; i += 3) {
      const d = Math.abs(i - x) / w, near = Math.exp(-d * d * 14);
      const amp = 3 + shown * (74 - k * 16) * near;
      const yy = y + Math.sin(i * 0.021 + clock * 2.2 + k * 0.9) * amp + Math.sin(i * 0.047 - clock * 3.1 + k) * amp * 0.45;
      i ? g.lineTo(i, yy) : g.moveTo(i, yy);
    }
    g.stroke();
  }
  g.globalAlpha = 1;
}
function sea(w, h, x, y, r) {
  ["#12677c", "#0f7f8c", "#0c5d70"].forEach((color, k) => {
    const base = y + r * (0.15 + k * 0.42), amp = 7 + k * 2 + shown * (46 - k * 8);
    g.fillStyle = color; g.beginPath(); g.moveTo(0, h);
    for (let i = 0; i <= w + 6; i += 6)
      g.lineTo(i, base + Math.sin(i * (0.0085 - k * 0.0012) + clock * (1 + k * 0.35) + k * 2) * amp + Math.sin(i * 0.019 - clock * 0.8 + k) * amp * 0.3);
    g.lineTo(w, h); g.fill();
  });
}
