"""The brain: understands the request, calls tools, remembers the conversation, writes the reply.

1. n8n workflow (AI Agent + Gemini + memory + tools), when n8n is running.
2. Built-in agent (same instructions, same tools) if n8n is closed: Gemini, then Groq as a spare.
"""
import json
import time
from collections import defaultdict, deque

import requests

from . import config, gemini, prompt, tools, web

MAX_STEPS = 5                                                     # tool calls in a row, at most
_memory = defaultdict(lambda: deque(maxlen=config.MEMORY_WINDOW))  # session -> last messages
_owner = {}                                                       # session -> who answers it: "n8n" or "python"


class BrainError(RuntimeError):
    pass


def reset(session_id):
    _memory.pop(session_id, None)
    _owner.pop(session_id, None)


def think(business, session_id, message, vals):
    """Return {"reply", "steps", "engine", "notes"}. steps = every tool call, with input and output."""
    notes = []
    # n8n has its own memory: a conversation begun without it is finished without it, or it would forget the start
    if config.BRAIN in ("auto", "n8n") and _owner.get(session_id, "n8n") == "n8n" and n8n_is_up():
        try:
            answer = _n8n(business, session_id, message, vals)
            _remember(session_id, "n8n", message, answer["reply"])
            return {**answer, "notes": notes}
        except BrainError as exc:
            notes.append(f"n8n : {exc}")
    system = prompt.render(vals)
    history = list(_memory[session_id])
    steps = []
    for engine in (_gemini_agent, _groq_agent):
        if steps:                                     # a tool already acted: the spare model must not run it twice
            system += ("\n\nTOOLS ALREADY RUN FOR THIS MESSAGE (use these results, never run them again): "
                       + json.dumps(steps, ensure_ascii=False))
        try:
            reply, name = engine(business, session_id, system, history, message, steps)
        except (gemini.GeminiError, BrainError) as exc:
            notes.append(str(exc))
            continue
        _remember(session_id, "python", message, reply)
        return {"reply": reply, "steps": steps, "engine": name, "notes": notes}
    raise BrainError("; ".join(notes))


def _remember(session_id, owner, message, reply):
    _owner[session_id] = owner
    _memory[session_id] += [("user", message), ("assistant", reply)]


# ------------------------------------------------------------------ n8n
_n8n_state = {"checked": 0.0, "up": False}


def watch_n8n(business):
    """Looks for n8n every few seconds, in the background: the customer never waits for this check.

    The first question after n8n starts takes about ten seconds longer. We ask it ourselves, not the customer.
    n8n says it is ready a little before its workflow is: up to six tries, then the customer's question will do it.
    """
    tries = 0
    while True:
        if not n8n_is_up(0):
            tries = 0
        elif tries < 6:
            try:
                _n8n(business, "reveil", "Bonjour", prompt.values(business, "Reply in French.", "", {}))
                tries = 6
            except BrainError:
                tries += 1
        time.sleep(5)


def n8n_is_up(max_age=20):
    """Is n8n running? The answer is remembered for a few seconds."""
    if time.time() - _n8n_state["checked"] > max_age:
        base = config.N8N_WEBHOOK_URL.split("/webhook")[0]
        try:
            _n8n_state["up"] = requests.get(f"{base}/healthz", timeout=2).status_code == 200
        except requests.RequestException:
            _n8n_state["up"] = False
        _n8n_state["checked"] = time.time()
    return _n8n_state["up"]


def _n8n(business, session_id, message, vals):
    payload = {"sessionId": session_id, "business": business.id, "message": message, **vals}
    try:
        r = requests.post(config.N8N_WEBHOOK_URL, json=payload, timeout=(2, 20))
    except requests.RequestException as exc:
        raise BrainError(f"pas de réponse ({type(exc).__name__})") from exc
    if r.status_code != 200:
        raise BrainError(f"erreur {r.status_code} : {r.text[:160]}")
    try:
        data = r.json()
    except ValueError as exc:
        raise BrainError("réponse illisible") from exc
    data = data[0] if isinstance(data, list) and data else data
    if not data.get("reply"):
        raise BrainError("réponse vide")
    steps = [{"tool": s.get("tool"), "input": _decode(s.get("input")), "output": _decode(s.get("output"))}
             for s in data.get("steps") or []]
    return {"reply": data["reply"].strip(), "steps": steps, "engine": "n8n"}


def _decode(value):
    """n8n returns tool results as JSON text, sometimes wrapped in a list."""
    for _ in range(5):
        if isinstance(value, str):
            try:
                value = json.loads(value)
            except ValueError:
                return value
        elif isinstance(value, list) and len(value) == 1:
            value = value[0]
        elif isinstance(value, dict) and set(value) == {"response"}:
            value = value["response"]
    return value


# ------------------------------------------------------------------ built-in agent: Gemini
def _gemini_agent(business, session_id, system, history, message, steps):
    contents = [{"role": "user" if who == "user" else "model", "parts": [{"text": text}]} for who, text in history]
    contents.append({"role": "user", "parts": [{"text": message}]})
    for _ in range(MAX_STEPS + 1):
        content, model = gemini.generate(contents, system=system, tools=tools.declarations(business), timeout=9)
        calls = [p["functionCall"] for p in content["parts"] if "functionCall" in p]
        if not calls:
            reply = gemini.text_of(content)
            if not reply:
                raise gemini.GeminiError(f"{model}: empty reply")
            return reply, model
        contents.append(content)                      # sent back unchanged (thought signatures)
        results = []
        for call in calls:
            output = tools.run(business, session_id, call["name"], call.get("args"))
            steps.append({"tool": call["name"], "input": call.get("args") or {}, "output": output})
            result = {"name": call["name"], "response": {"result": output}}
            if call.get("id"):
                result["id"] = call["id"]
            results.append({"functionResponse": result})
        contents.append({"role": "user", "parts": results})
    raise gemini.GeminiError("too many tool calls in a row")


# ------------------------------------------------------------------ built-in agent: Groq (spare)
def _groq_agent(business, session_id, system, history, message, steps):
    if not config.GROQ_API_KEY:
        raise BrainError("La clé GROQ_API_KEY est vide dans le fichier .env")
    messages = [{"role": "system", "content": system}]
    messages += [{"role": who, "content": text} for who, text in history]
    messages.append({"role": "user", "content": message})
    functions = [{"type": "function", "function": d} for d in tools.declarations(business)]
    for _ in range(MAX_STEPS + 1):
        try:
            r = web.post(f"{config.GROQ_BASE}/chat/completions", timeout=(4, 20),
                              headers={"Authorization": f"Bearer {config.GROQ_API_KEY}"},
                              json={"model": config.GROQ_CHAT_MODEL, "messages": messages, "tools": functions,
                                    "reasoning_effort": "low", "max_completion_tokens": 900})
        except requests.RequestException as exc:
            raise BrainError(f"Groq est injoignable ({type(exc).__name__})") from exc
        if r.status_code != 200:
            raise BrainError(f"Groq: error {r.status_code}: {r.text[:160]}")
        answer = r.json()["choices"][0]["message"]
        if not answer.get("tool_calls"):
            if not (answer.get("content") or "").strip():
                raise BrainError("Groq: empty reply")
            return answer["content"].strip(), config.GROQ_CHAT_MODEL
        messages.append({"role": "assistant", "content": answer.get("content") or "",
                         "tool_calls": answer["tool_calls"]})
        for call in answer["tool_calls"]:
            args = _decode(call["function"]["arguments"]) or {}
            output = tools.run(business, session_id, call["function"]["name"], args if isinstance(args, dict) else {})
            steps.append({"tool": call["function"]["name"], "input": args, "output": output})
            messages.append({"role": "tool", "tool_call_id": call["id"], "content": json.dumps(output)})
    raise BrainError("Groq: too many tool calls in a row")
