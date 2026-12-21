"""Single Gemini REST call point; replace this function to switch AI providers."""

import json
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


MODEL_NAME = "gemini-3.5-flash-lite"
API_URL = f"https://generativelanguage.googleapis.com/v1beta/models/{MODEL_NAME}:generateContent"
FIELDS = (
    "name", "phone", "city", "area", "landmark", "problem_type", "description", "since_when"
)
SCHEMA = {
    "type": "object",
    "properties": {
        "intent": {
            "type": "string",
            "enum": ["complaint", "off_topic", "dont_know", "urgent_danger"],
        },
        "updates": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "field": {"type": "string", "enum": list(FIELDS)},
                    "value": {"type": "string"},
                    "evidence": {"type": "string"},
                },
                "required": ["field", "value", "evidence"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["intent", "updates"],
    "additionalProperties": False,
}


def call_ai(message, current_answers):
    """Make one JSON-only Gemini request and return its checked JSON object."""
    api_key = ""
    env_file = Path(".env")
    if env_file.exists():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            entry = line.strip()
            if entry.startswith("GEMINI_API_KEY="):
                api_key = entry.split("=", 1)[1].strip().strip("\"'")
                break
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY is missing from .env")

    private_context = {
        field: value
        for field, value in current_answers.items()
        if field not in ("name", "phone", "consent")
    }
    instructions = """Return JSON only in the supplied schema. Extract every field explicitly
present in the latest caller sentence. Never guess. Each update needs exact quote
evidence from that sentence. Preserve the caller's own words for description and
since_when. Normalize problem_type only to water supply, garbage, streetlight,
or other, and only when the caller's words support it. Do not set consent. Classify
off-topic replies, explicit I don't know, and immediate danger to life separately.
For danger to life use urgent_danger. Current values are context for corrections;
return only fields stated or corrected in the latest sentence."""
    prompt = (
        f"{instructions}\n\nCurrent details for correction context: "
        f"{json.dumps(private_context, ensure_ascii=False)}\n\n"
        f"Latest caller sentence: {message}"
    )
    payload = {
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {
            "responseMimeType": "application/json",
            "responseJsonSchema": SCHEMA,
            "temperature": 0,
            "maxOutputTokens": 512,
        },
    }
    request = Request(
        API_URL,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json", "x-goog-api-key": api_key},
        method="POST",
    )
    try:
        with urlopen(request, timeout=30) as response:
            body = json.loads(response.read().decode("utf-8"))
        result = json.loads(body["candidates"][0]["content"]["parts"][0]["text"])
    except (HTTPError, URLError, TimeoutError, UnicodeError, json.JSONDecodeError, KeyError, IndexError, TypeError) as error:
        raise RuntimeError("Gemini request failed or returned invalid JSON") from error

    if (
        not isinstance(result, dict)
        or result.get("intent") not in ("complaint", "off_topic", "dont_know", "urgent_danger")
        or not isinstance(result.get("updates"), list)
    ):
        raise RuntimeError("Gemini returned JSON that does not match the expected fields")
    return result
