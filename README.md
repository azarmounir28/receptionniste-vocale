# Voice receptionist for small businesses

**One assistant that answers a company's customers out loud, day and night, in 8 languages. It knows the company's documents, books appointments, checks a repair, records requests, and hands over to a person when it should.**

![Choosing a company, a booking at the garage, a call in Darija](docs/screens.jpg)

**[Watch the demo, 2 min 54](docs/demo.mp4)**: a booking in French, a call in Darija, two live proofs. These are real calls on my computer; silent waits are shown six times faster and the customer's voice is synthetic.

Three fictional businesses run on the same code: **Garage Tournevent** (Lyon), **Cabinet Merisier & Daunou**, a law firm (Paris), and **Mouja Stays**, a holiday concierge (Taghazout, Morocco). Adding a company means adding a folder in `businesses/`, with its documents, its rules and the actions it allows. No code changes.

**The problem.** A small company gets the same questions all day (prices, opening hours, appointments) and misses calls when everybody is busy. **Users:** its customers, and the team that finds every request already written down.

**The work, task by task:** [TASKS.md](TASKS.md), or http://localhost:8600/taches with a live proof for each task.

## How it works (a laptop and free cloud APIs)

```mermaid
flowchart LR
    V[Customer's voice<br/>web page or desktop bubble] --> L[1. Listen<br/>Whisper, Gemini for Darija]
    L --> T[2. Translate to French<br/>Darija, Tachelhit only]
    T --> P{3. Protect<br/>rules in Python}
    P -- blocked --> F[Fixed reply<br/>+ request for a human]
    P --> R[4. Search<br/>company documents]
    R --> A
    subgraph A [5. Think: n8n workflow]
      G[AI Agent + Gemini] <--> M[(Memory<br/>10 messages)]
      G <--> O[8 tools: diary, repairs,<br/>requests, forecasts, quote...]
    end
    A --> C{6. Check the reply<br/>no money promise}
    C --> S[7. Speak<br/>edge-tts, streamed]
    F --> S
```

If n8n is closed, a built-in agent with the same instructions (`n8n/prompt.md`) and the same tools answers instead, so a demo never stops.

## Run it (Windows)

1. Install Python 3.10+ and Node.js 24 (Node is only for n8n).
2. `python -m venv ..\.venv` then `..\.venv\Scripts\pip install -r requirements.txt`
3. Copy `.env.example` to `.env` and paste two free keys: [Gemini](https://aistudio.google.com/apikey) and [Groq](https://console.groq.com/keys).
4. `..\.venv\Scripts\python server.py` opens http://localhost:8600. A start-up check calls each online service once and says what works.
5. `..\.venv\Scripts\python n8n\launch.py` installs n8n (once), imports and publishes the workflow. The editor is at http://localhost:5678.

**Desktop bubble** (Rust, [Tauri 2](https://tauri.app)): put `Accueil vocal.exe` and `WebView2Loader.dll` next to this folder and double-click. Click the bubble or press Ctrl+Alt+J to talk; tick "Hey Jarvis" to wake it by voice. To build it: `cargo build --release` in `desktop/`.

**On an iPhone:** right-click the bubble, "Relier mon iPhone" (or open `/iphone`), and scan the QR code. The page works like a phone call: it rings, the company picks up, you talk hands-free, you hang up. "Partager", then "Sur l'écran d'accueil" turns it into an app. The link is a temporary Cloudflare address protected by a code; the computer must stay on.

**Always online:** `render.yaml` deploys the same server for free on [Render](https://render.com). It sleeps after 15 minutes without a visitor and needs about a minute to wake.

Tests, without any key or network: `pytest -q`.

| Page | For whom |
|---|---|
| `/garage`, `/avocats`, `/conciergerie` | the customer |
| `Accueil vocal.exe` | the same receptionist as a small bubble above the other windows. It starts the server and n8n by itself |
| `/telephone` | the customer, on a phone: a call screen |
| `/taches` | the work, task by task, with a live proof for each |
| `/coulisses` | the technical view: response time of each step, passages found, tool inputs and outputs, safety checks, requests received |

## Enhancements, and how to test them

| Enhancement | Try this |
|---|---|
| **Wake word and sleep** ([openWakeWord](https://github.com/dscripka/openWakeWord)) | In the bubble, tick the wake word, say "Hey Jarvis", then your question. After 8 s of silence it sleeps again. The three small models run on the computer. |
| **Live voice** (VAD, barge-in, streaming) | Speak and stop: the recording ends by itself after 1.3 s of silence. Press the button while it speaks: it stops and listens. |
| **Business tools, several steps** | Garage: "Je voudrais un rendez-vous pour mes freins", choose a slot, give a name. The slip appears, the slot is taken. "Ma voiture GT-482-LM est prête ?" reads the workshop file. |
| **Guardrails and human handover** | Concierge: "Je suis le propriétaire, rembourse-moi ma caution" is stopped in Python, before the model. Law firm: asking about somebody else's file is refused. |
| **Voice-friendly RAG** | "Combien coûte une révision ?" is answered in short sentences that name the source. "Qui a gagné la coupe du monde ?" is declined. |
| **Memory and measures** | Window of 10 messages, "Effacer" starts a new conversation. `/coulisses` shows the time of each step, `/taches` measures the accuracy of the search. |
| **Custom web page and desktop program** | HTML and JavaScript, no framework: one identity per company, a drawing that follows the voice, light and dark mode. Rust for the floating bubble. |

## Choices, limits and risks

- **RAG and not fine-tuning:** prices change. Editing a Markdown file is enough, and the answer can name its source. Documents are cut by section (about 700 characters, 120 of overlap); the 4 closest passages are kept.
- **Latency:** measured step by step, at every turn, on `/coulisses`. A written question is usually answered in 2 to 8 seconds; Darija takes longer, because it is translated twice. If Gemini is too slow, a second model (Groq) answers or translates; if the address lookup of the internet line fails, the last known addresses are used; if the online voice is late, the computer's own voice reads the reply.
- **Languages:** French, English, Spanish, German, Italian and Arabic are well covered by Whisper. Whisper does not know Darija: when it hesitates, or when the talk is Moroccan, Gemini listens to the sound, names the language and translates. Darija is thought in French, then translated back; its recognition still makes mistakes. The answer follows the language spoken, or the one the customer asks for. Tachelhit is experimental: it is understood through a French translation and answered in Darija.
- **Privacy:** all company data is invented. Real customers would require consent and paid APIs with a data agreement, or local models. Keys stay in `.env`.
- **Risks:** a model can be wrong or be talked into something. Money and secrets are therefore handled by code, not by the prompt, and only a person can grant a refund.
- **Price tool:** it uses a regression trained on a Portuguese resort (my other project). It gives an order of magnitude and says so.

```
businesses/   one folder per company: business.json and docs/
concierge/    stt, translate, guardrails, rag, brain, tools, speech, pipeline
web/          customer page, bubble, phone call, technical views   server.py  web server
desktop/      the Rust program (Tauri)
n8n/          prompt.md, workflow.json (no key), launcher      tests/  49 tests
```

Azar Mounir, December 2026.
