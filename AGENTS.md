# Instructions for AI coding agents (Antigravity, ZCode, Claude Code...)

Read `README.md` for the architecture and `TASKS.md` for the state of the work. Keep the order, the names and the numbers of `TASKS.md`.

## Rules
- Never open, print or commit `.env`. Never write an API key in the code, in `n8n/credential.json` or in a log.
- All company data is fictional. Do not add real people or real companies.
- The customer pages (`web/index.html`, `web/bubble.html`) never show a technical word. Technical details go to `/coulisses` and `/taches`.
- Money, secrets and other people's data are decided in `concierge/guardrails.py`, never by the prompt.
- `n8n/prompt.md` and `concierge/tools.py` are shared by n8n and the Python agent. After changing one of them, run `python n8n/build_workflow.py`.
- Keep the code short and explain the "why" in comments. The author must be able to explain every line.

## Commands (Windows, from this folder)
- Tests, no key and no network: `..\.venv\Scripts\python -m pytest -q`
- Server: `..\.venv\Scripts\python server.py`, then http://localhost:8600
- n8n: `..\.venv\Scripts\python n8n\launch.py`, then http://localhost:5678
- Desktop bubble: `cargo build --release` in `desktop/`

## After each change
1. Run the tests.
2. Update the row of the task in `TASKS.md`: what changed, where, how to check it. Write "done" only for what was really run.
3. Say in French, in three sentences at most, what was changed and why.
