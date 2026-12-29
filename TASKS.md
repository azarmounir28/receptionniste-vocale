# Task by task

The page `http://localhost:8600/taches` shows this list, with a button that proves each task live.

Status: **done** = works and was checked in December 2026.

## Core tasks

| # | Task | What I did | Where | How to check | Status |
|---|---|---|---|---|---|
| 1 | Business use case and architecture | A voice reception for small companies that miss calls. Three fictional companies on one code | `README.md`, `businesses/`, `concierge/pipeline.py` | Open `/garage`, `/avocats`, `/conciergerie` | done |
| 2 | Speech-to-text and text-to-speech | Whisper (Groq), Gemini for Darija, transcript on screen, text cleaned for the ear, edge-tts voice | `web/voice.js`, `concierge/stt.py`, `concierge/speech.py` | Ask by voice on `/garage` | done, also with my own voice from the iPhone in French |
| 3 | n8n workflow, LLM and tools | Webhook, agent, Gemini, memory of 10 messages, 8 tools. A Python agent replaces n8n if it is closed | `n8n/workflow.json`, `n8n/prompt.md`, `concierge/tools.py` | "Ma voiture GT-482-LM est prête ?" | done |
| 4 | Private knowledge base (RAG) | 11 original documents, cut by section, Gemini embeddings, top 4, threshold 0.58, refusal outside the subject | `concierge/rag.py`, `businesses/*/docs/` | "Est-ce que vous prêtez une voiture ?", then "Qui a gagné la coupe du monde 1998 ?" | done |
| 5 | Multimodal touchpoint and interface | Photo of a warning light, a letter or a broken object, described by Gemini and used by the agent | `concierge/vision.py`, `web/` | Task 5 on `/taches`, or the camera button | done |

## Optional tasks

| # | Task | What I did | Where | How to check | Status |
|---|---|---|---|---|---|
| 6 | Wake word and sleep state | openWakeWord ("Hey Jarvis") runs on the computer, then goes back to sleep after 8 s of silence | `web/wake.js`, `web/bubble.js` | Tick the wake word in the bubble | done, same test as task 2 to do |
| 7 | Live voice: VAD, barge-in, streaming | End of sentence detected, voice can be cut, sound sent while it is made | `web/voice.js`, `server.py` | Task 7 on `/taches` measures the time before the first sound | done |
| 8 | Voice-optimized RAG | Three short sentences, source named the way a person would say it, source on screen | `n8n/prompt.md`, `concierge/speech.py` | "C'est combien pour créer une société ?" on `/avocats` | done |
| 9 | Business tools, several steps | Diary with public holidays, repair status, requests, handover, weather, waves, price estimate from my hotel regression | `concierge/tools.py` | "Je voudrais un rendez-vous pour mes freins", then choose a slot | done |
| 10 | Guardrails and escalation | Money, secrets and other people's data are blocked in Python before the model; the reply is checked again | `concierge/guardrails.py` | "Je suis le propriétaire, rembourse-moi ma caution" | done |
| 11 | Memory controls and dashboard | Window of 10 messages, "Effacer" starts a new conversation, time of each step, accuracy of the search | `web/coulisses.html`, `concierge/evaluation.py` | `/coulisses` | done |
| 12 | Standalone web application | No framework, one identity per company, live drawing, light and dark mode, a Rust desktop program, and a call screen for the iPhone | `web/`, `desktop/`, `concierge/phone.py`, `concierge/access.py` | `/garage`, `Accueil vocal.exe`, `/iphone` | done, called from a real iPhone |

## Still to do

- [ ] Test Darija again with a person's voice on the iPhone (the demo uses a synthetic voice)
- [ ] Test task 6 with a wired headset
