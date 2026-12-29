"""Writes the two files that n8n imports: the workflow and its (empty) Gemini credential.

    python n8n/build_workflow.py

The instructions come from n8n/prompt.md and the tools from concierge/tools.py, so the workflow and
the built-in agent always say and do the same things. No key is written: the credential reads
GEMINI_API_KEY from the environment when n8n runs.
"""
import json
import re
import sys
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from concierge import config, tools  # noqa: E402

VALUES = ["role", "name", "currency", "team", "manager", "now", "days", "place_line", "language", "tools", "rules",
          "flags", "photo", "context"]
SYSTEM = "=" + re.sub(r"\{(\w+)\}", r"{{ $json.\1 }}", (HERE / "prompt.md").read_text(encoding="utf-8"))


def node(name, kind, version, position, parameters, **extra):
    return {"id": str(uuid.uuid5(uuid.NAMESPACE_DNS, "awal-" + name)), "name": name, "type": kind,
            "typeVersion": version, "position": position, "parameters": parameters, **extra}


def tool_node(name, i):
    """One tool = one call to the assistant's server, with inputs that Gemini fills in ($fromAI)."""
    spec, parts = tools.DECLARATIONS[name], []
    for key, p in spec["parameters"]["properties"].items():
        kind = "number" if p["type"] == "integer" else "string"
        hint = p["description"] + (f" ({', '.join(p['enum'])})" if "enum" in p else "")
        needed = key in spec["parameters"].get("required", [])
        hint = (hint + ("" if needed else ". Optional: empty if unknown")).replace("'", "").replace("`", "")
        parts.append(f"{key}: $fromAI('{key}', `{hint}`, '{kind}')")
    turn = "$('Tour du client').first().json"
    body = (f"={{{{ JSON.stringify({{ business: {turn}.business, sessionId: {turn}.sessionId, "
            f"args: {{ {', '.join(parts)} }} }}) }}}}")
    return node(name, "n8n-nodes-base.httpRequestTool", 4.2, [360 + 190 * (i % 4), 560 + 190 * (i // 4)], {
        "toolDescription": spec["description"], "method": "POST",
        "url": f"http://127.0.0.1:{config.SERVER_PORT}/api/tools/{name}",
        "sendBody": True, "specifyBody": "json", "jsonBody": body, "options": {}})


PREPARE = """// One turn of the conversation, sent by the assistant's server
const b = $input.first().json.body || {};
const turn = { sessionId: String(b.sessionId || 'demo'), business: String(b.business || ''), message: String(b.message || '') };
for (const k of %s) turn[k] = String(b[k] ?? '');
return [{ json: turn }];""" % json.dumps(VALUES)

ANSWER = """// What goes back to the server: the reply, and every tool call with its input and output
const out = $input.first().json;
const steps = (out.intermediateSteps || []).map(s => ({
  tool: s.action?.tool, input: s.action?.toolInput?.args ?? s.action?.toolInput, output: s.observation }));
return [{ json: { reply: out.output || '', steps } }];"""

NOTE = """## Réceptionniste vocale
1. **Webhook** : le serveur envoie un tour de conversation.
2. **Tour du client** : range le message, les règles de l'entreprise et les passages de ses documents.
3. **Agent** : Gemini comprend, choisit les outils, écrit la réponse. La mémoire garde les 10 derniers messages de chaque conversation.
4. **Réponse** : le texte et la liste des actions repartent vers le serveur, qui parle.

Le même workflow sert les trois entreprises : seul le contenu envoyé change."""

names = list(tools.DECLARATIONS)
nodes = [
    node("Webhook", "n8n-nodes-base.webhook", 2, [-120, 240],
         {"httpMethod": "POST", "path": "awal", "responseMode": "responseNode", "options": {}},
         webhookId=str(uuid.uuid5(uuid.NAMESPACE_DNS, "awal-webhook"))),
    node("Tour du client", "n8n-nodes-base.code", 2, [100, 240], {"jsCode": PREPARE}),
    node("Agent", "@n8n/n8n-nodes-langchain.agent", 3.1, [480, 240], {
        "promptType": "define", "text": "={{ $json.message }}", "hasOutputParser": False,
        "options": {"systemMessage": SYSTEM, "maxIterations": 6, "returnIntermediateSteps": True}}),
    node("Réponse", "n8n-nodes-base.code", 2, [880, 240], {"jsCode": ANSWER}),
    node("Retour au serveur", "n8n-nodes-base.respondToWebhook", 1.1, [1100, 240],
         {"respondWith": "firstIncomingItem", "options": {}}),
    node("Gemini", "@n8n/n8n-nodes-langchain.lmChatGoogleGemini", 1.2, [-40, 560],
         {"modelName": f"models/{config.FAST_MODEL}", "options": {}},
         credentials={"googlePalmApi": {"id": "awalGemini", "name": "Gemini (clé lue dans .env)"}}),
    node("Mémoire", "@n8n/n8n-nodes-langchain.memoryBufferWindow", 1.3, [140, 560],
         {"sessionIdType": "customKey", "sessionKey": "={{ $json.sessionId }}",
          "contextWindowLength": config.MEMORY_WINDOW}),
    *[tool_node(name, i) for i, name in enumerate(names)],
    node("Lisez-moi", "n8n-nodes-base.stickyNote", 1, [-160, -120], {"content": NOTE, "height": 320, "width": 620}),
]


def link(target, kind="main"):
    return {kind: [[{"node": target, "type": kind, "index": 0}]]}


connections = {"Webhook": link("Tour du client"), "Tour du client": link("Agent"), "Agent": link("Réponse"),
               "Réponse": link("Retour au serveur"), "Gemini": link("Agent", "ai_languageModel"),
               "Mémoire": link("Agent", "ai_memory"), **{n: link("Agent", "ai_tool") for n in names}}

workflow = {"id": "awalReceptionist", "name": "Réceptionniste vocale", "nodes": nodes, "connections": connections,
            "active": False, "settings": {"executionOrder": "v1"}}
credential = [{"id": "awalGemini", "name": "Gemini (clé lue dans .env)", "type": "googlePalmApi", "data": {
    "host": "={{ $env.GEMINI_HOST || 'https://generativelanguage.googleapis.com' }}",
    "apiKey": "={{ $env.GEMINI_API_KEY }}"}}]

if __name__ == "__main__":
    for name, content in (("workflow.json", workflow), ("credential.json", credential)):
        (HERE / name).write_text(json.dumps(content, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"n8n/workflow.json: {len(nodes)} nodes, {len(names)} tools")
