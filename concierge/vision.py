"""Multimodal touchpoint: the customer sends a photo (warning light, letter, broken item).

Gemini turns the photo into a short structured description, given to the agent with the question.
"""
import base64
import json

from . import gemini

PROMPT = (
    "You work for {role}. Look at the customer's photo and answer ONLY with JSON with these keys: "
    '"item" (what the photo shows), "problem" (visible damage, warning or deadline, or "none visible"), '
    '"severity" ("low", "medium" or "high"), "safety_risk" (true or false), '
    '"suggested_action" (one short sentence for the team). Write the values in French. '
    "Customer's description: {description}"
)


def analyze_photo(image_bytes, mime_type="image/jpeg", description="", role="a customer service desk"):
    content, _ = gemini.generate([{"role": "user", "parts": [
        {"inline_data": {"mime_type": mime_type, "data": base64.b64encode(image_bytes).decode()}},
        {"text": PROMPT.format(role=role, description=description or "(no description)")}]}], as_json=True)
    text = gemini.text_of(content)
    try:
        return json.loads(text)
    except ValueError:
        return {"item": "photo", "problem": text[:300], "severity": "medium", "safety_risk": False,
                "suggested_action": "À vérifier par l'équipe"}
