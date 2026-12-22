"""Single Gemini REST call point; replace this function to switch AI providers."""

import json
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from settings import CITY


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
            "enum": ["complaint", "question", "off_topic", "dont_know", "urgent_danger"],
        },
        "updates": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "field": {"type": "string", "enum": list(FIELDS)},
                    "value": {"type": "string"},
                },
                "required": ["field", "value"],
                "additionalProperties": False,
            },
        },
        "summary": {"type": "string"},
    },
    "required": ["intent", "updates", "summary"],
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
    instructions = f"""Return only JSON matching the schema. Extract all explicitly stated
fields from the latest caller sentence. For each field return only the clean value,
not surrounding phrases (for example, for 'My name is Asha Rao', name is 'Asha Rao').
Never guess. Keep description and since_when in the caller's words. Use only these
problem types: water supply, garbage, streetlight, other. The supported city is {CITY}. Never set consent. Mark a
question as question and unrelated text as off_topic; return no updates for either.
Classify 'I don't know' as dont_know and immediate danger as urgent_danger. Include
one short English summary based only on facts stated by the caller; otherwise use an
empty summary. Current values are context only; return only fields stated or corrected
in the latest sentence."""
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
        or result.get("intent") not in ("complaint", "question", "off_topic", "dont_know", "urgent_danger")
        or not isinstance(result.get("updates"), list)
        or not isinstance(result.get("summary"), str)
    ):
        raise RuntimeError("Gemini returned JSON that does not match the expected fields")
    return result
