"""Single Gemini REST call point; replace this function to switch AI providers."""

import json
import time
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from settings import CITY


class AIProviderError(RuntimeError):
    """Safe provider failure with a non-sensitive reason code."""

    def __init__(self, reason):
        self.reason = reason
        super().__init__(reason)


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
                    "evidence": {"type": "string"},
                },
                "required": ["field", "value", "evidence"],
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
        raise AIProviderError("configuration error")

    private_context = {
        field: value
        for field, value in current_answers.items()
        if field not in ("name", "phone", "consent")
    }
    instructions = f"""Return only JSON matching the schema. Extract all explicitly stated
fields from the latest caller sentence. For each field return only the clean value,
not surrounding phrases (for example, for 'My name is Asha Rao', name is 'Asha Rao').
Include a verbatim evidence quote of at most 8 words for each field. Never guess.
Keep description and since_when in the caller's words. The area is the neighbourhood
name exactly as spoken, including words like Reclamation, Camp or Park Site, and ends
where 'near' or 'by' starts. Use only these
If the caller says near, by, opposite, next to or beside followed by a place, always
return that place as the landmark. Examples: 'leak near Pine Circle' means landmark
'Pine Circle'; 'bins by Bluebird Market' means landmark 'Bluebird Market'.
problem types: water supply, garbage, streetlight, other. The supported city is {CITY}. Never set consent. Mark a
question as question and unrelated text as off_topic; return no updates for either.
Classify 'I don't know' as dont_know and immediate danger as urgent_danger. Include
one short English summary based only on facts stated by the caller; it must never
include the caller's name or phone number. Otherwise use an empty summary. Current
values are context only; return only fields stated or corrected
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
            "maxOutputTokens": 1024,
        },
    }
    request = Request(
        API_URL,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json", "x-goog-api-key": api_key},
        method="POST",
    )
    for attempt in range(2):
        try:
            with urlopen(request, timeout=30) as response:
                raw_body = response.read().decode("utf-8")
        except HTTPError as error:
            if error.code in (429, 503) and attempt == 0:
                time.sleep(20 if error.code == 429 else 2)
                continue
            raise AIProviderError(f"HTTP {error.code}") from None
        except URLError as error:
            reason = "timeout" if isinstance(error.reason, TimeoutError) else "network error"
            raise AIProviderError(reason) from None
        except TimeoutError:
            raise AIProviderError("timeout") from None
        except OSError:
            raise AIProviderError("network error") from None
        except UnicodeError:
            raise AIProviderError("invalid JSON") from None

        try:
            body = json.loads(raw_body)
        except json.JSONDecodeError:
            raise AIProviderError("invalid JSON") from None
        try:
            candidate = body["candidates"][0]
            if candidate.get("finishReason") == "MAX_TOKENS":
                raise AIProviderError("reply cut off")
            result = json.loads(candidate["content"]["parts"][0]["text"])
        except AIProviderError:
            raise
        except (KeyError, IndexError, TypeError, json.JSONDecodeError):
            raise AIProviderError("invalid JSON") from None

        if (
            not isinstance(result, dict)
            or result.get("intent") not in ("complaint", "question", "off_topic", "dont_know", "urgent_danger")
            or not isinstance(result.get("updates"), list)
            or not isinstance(result.get("summary"), str)
        ):
            raise AIProviderError("invalid JSON")
        return result

    raise AIProviderError("HTTP 429")
