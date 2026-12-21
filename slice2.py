"""Slice 2 typed complaint conversation with guarded Gemini REST extraction."""

import json
import re
import string
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from form import ComplaintForm


MODEL_NAME = "gemini-3.5-flash-lite"
CITY = "Mumbai"
API_URL = f"https://generativelanguage.googleapis.com/v1beta/models/{MODEL_NAME}:generateContent"
EXTRACT_FIELDS = (
    "name", "phone", "city", "area", "landmark", "problem_type", "description", "since_when"
)
INTENTS = ("complaint", "off_topic", "dont_know", "urgent_danger")
RESPONSE_SCHEMA = {
    "type": "object",
    "properties": {
        "intent": {"type": "string", "enum": list(INTENTS)},
        "updates": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "field": {"type": "string", "enum": list(EXTRACT_FIELDS)},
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
SYSTEM_PROMPT = """Return JSON only in the supplied schema. Extract every field explicitly
present in the latest caller sentence. Never guess. Each update needs exact quote
evidence from that sentence. Preserve the caller's own words for description and
since_when. Normalize problem_type only to water supply, garbage, streetlight,
or other, and only when the caller's words support it. Do not set consent. Classify
off-topic replies, explicit I don't know, and immediate danger to life separately.
For danger to life use urgent_danger. Current values are context for corrections;
return only fields stated or corrected in the latest sentence."""
LABELS = {
    "name": "Name",
    "phone": "Phone",
    "city": "City",
    "area": "Area or ward",
    "landmark": "Landmark",
    "problem_type": "Problem type",
    "description": "Caller description",
    "summary": "English summary",
    "since_when": "Since when",
}


def normalize_yes_no(text):
    return text.strip(string.whitespace + string.punctuation).casefold()


def load_api_key(env_path=".env"):
    """Read GEMINI_API_KEY without displaying it."""
    path = Path(env_path)
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            stripped = line.strip()
            if stripped.startswith("GEMINI_API_KEY="):
                value = stripped.split("=", 1)[1].strip().strip("\"'")
                if value:
                    return value
    raise RuntimeError("GEMINI_API_KEY is missing from .env")


def validate_phone(value):
    """Return true for ten digits, optionally prefixed by +91 and spaces."""
    compact = value.replace(" ", "")
    if compact.startswith("+91"):
        compact = compact[3:]
    return re.fullmatch(r"[0-9]{10}", compact) is not None


def build_summary(answers):
    """Make a short English summary from the accepted category only."""
    category = answers.get("problem_type", "unknown")
    return f"{category.capitalize()} issue reported."


def update_is_supported(update, message):
    """Check a model update against allowed fields, exact evidence, and validators."""
    if not isinstance(update, dict):
        return False
    field, value, evidence = update.get("field"), update.get("value"), update.get("evidence")
    if field not in EXTRACT_FIELDS or not isinstance(value, str) or not value.strip():
        return False
    if not isinstance(evidence, str) or not evidence.strip() or evidence.casefold() not in message.casefold():
        return False
    value = value.strip()
    if field == "phone":
        return value.casefold() in message.casefold() and validate_phone(value)
    if field == "city" and value.casefold() != CITY.casefold():
        return False
    if field == "problem_type":
        return value.casefold() in ComplaintForm.PROBLEM_TYPES and evidence.casefold() in message.casefold()
    if value.casefold() not in message.casefold():
        return False
    return True


class GeminiExtractor:
    """Use the standard-library HTTP client and ask Gemini for JSON only."""

    def __init__(self, api_key=None, timeout=30):
        self.api_key = api_key if api_key is not None else load_api_key()
        self.timeout = timeout

    def extract(self, message, current_answers):
        context = {key: val for key, val in current_answers.items() if key not in ("name", "phone", "consent")}
        prompt = (
            f"{SYSTEM_PROMPT}\n\nAccepted details for correction context: "
            f"{json.dumps(context, ensure_ascii=False)}\n\nLatest caller sentence: {message}"
        )
        payload = {
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {
                "responseMimeType": "application/json",
                "responseJsonSchema": RESPONSE_SCHEMA,
                "temperature": 0,
                "maxOutputTokens": 512,
            },
        }
        request = Request(
            API_URL,
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={"Content-Type": "application/json", "x-goog-api-key": self.api_key},
            method="POST",
        )
        try:
            with urlopen(request, timeout=self.timeout) as response:
                body = json.loads(response.read().decode("utf-8"))
        except (HTTPError, URLError, TimeoutError, json.JSONDecodeError, UnicodeError) as error:
            raise RuntimeError("Gemini request failed") from error
        try:
            result = json.loads(body["candidates"][0]["content"]["parts"][0]["text"])
        except (KeyError, IndexError, TypeError, json.JSONDecodeError) as error:
            raise RuntimeError("Gemini did not return valid JSON") from error
        if (
            not isinstance(result, dict)
            or result.get("intent") not in INTENTS
            or not isinstance(result.get("updates"), list)
        ):
            raise RuntimeError("Gemini returned JSON that does not match the expected fields")
        return result


class Slice2Conversation:
    """Manage extraction, missing answers, read-back, and caller-only consent."""

    def __init__(self, extractor):
        self.extractor = extractor
        self.form = ComplaintForm()
        self.summary = ""
        self.awaiting_confirmation = False
        self.confirmed = False
        self.stopped = False
        self.ai_enabled = extractor is not None
        self.pending_field = "description"
        self.idk_count = {}
        self.manual_correction_fields = None
        self.manual_correction_index = 0

    @property
    def first_prompt(self):
        return "Please describe the problem in your own words."

    def respond(self, message):
        """Process one caller message and return a one-question-at-a-time reply."""
        message = message.strip()
        if self.stopped or self.confirmed:
            return "This conversation has ended. Nothing was filed."
        if normalize_yes_no(message) == "cancel":
            self.stopped = True
            return "Cancelled. Nothing was filed."
        if describes_immediate_danger(message):
            self.stopped = True
            return "Call emergency services at 112 now. This conversation is stopped."
        if self.awaiting_confirmation:
            answer = normalize_yes_no(message)
            if answer == "yes":
                self.form.set_answer("consent", "yes")
                self.confirmed = True
                self.awaiting_confirmation = False
                return "Thank you. Your yes is recorded as consent. This prototype has not filed anything."
            if answer == "no":
                return "What should I change? Say the detail to change, or say cancel."

        if not self.ai_enabled:
            return self._manual_answer(message)

        try:
            result = self.extractor.extract(message, dict(self.form.answers))
        except RuntimeError:
            self.ai_enabled = False
            if self.awaiting_confirmation:
                return self._begin_manual_correction()
            if is_dont_know(message):
                return self._handle_dont_know(self.pending_field)
            reply = self._save_manual_value(self.pending_field, message)
            return "The text helper is unavailable. I will ask each detail directly.\n" + reply

        if result["intent"] == "urgent_danger" or describes_immediate_danger(message):
            self.stopped = True
            return "Call emergency services at 112 now. This conversation is stopped."
        if result["intent"] == "off_topic":
            return self._repeat_prompt("That is outside this complaint service.")

        asked_field = self.pending_field
        self._apply_updates(message, result["updates"])
        if result["intent"] == "dont_know":
            if asked_field == "consent":
                return "Say yes to file, say what to change, or say cancel."
            if asked_field in self.form.answers:
                return self._next_prompt()
            return self._handle_dont_know(asked_field)

        self.idk_count.pop(asked_field, None)
        return self._next_prompt()

    def _apply_updates(self, message, updates):
        for update in updates:
            if not update_is_supported(update, message):
                continue
            field = update["field"]
            value = update["value"].strip()
            if field == "problem_type":
                value = value.casefold()
            try:
                self.form.set_answer(field, value)
            except ValueError:
                continue
        self._refresh_summary()

    def _handle_dont_know(self, field):
        if field not in self.form.REQUIRED_FIELDS or field == "consent":
            field = self._next_missing()
        if field is None:
            return self._next_prompt()
        self.idk_count[field] = self.idk_count.get(field, 0) + 1
        if self.idk_count[field] == 1:
            return self._repeat_prompt(
                f"I still need {LABELS.get(field, field)} to record the complaint correctly. Please try once more."
            )
        if field in ("phone", "city"):
            self.stopped = True
            return f"{LABELS[field]} is required. Without it nothing can be filed. This conversation is stopped."
        self.form.set_answer(field, "unknown")
        self._refresh_summary()
        return self._next_prompt()

    def _begin_manual_correction(self):
        self.awaiting_confirmation = False
        self.manual_correction_fields = list(EXTRACT_FIELDS)
        self.manual_correction_index = 0
        self.pending_field = self.manual_correction_fields[0]
        return (
            "The text helper is unavailable. I will ask each detail directly so you can correct it.\n"
            + self._field_prompt(self.pending_field)
        )

    def _next_missing(self):
        for field in self.form.REQUIRED_FIELDS:
            if field != "consent" and field not in self.form.answers:
                return field
        return None

    def _next_prompt(self, prefix=""):
        missing = self._next_missing()
        if missing is not None:
            self.pending_field = missing
            prompt = self._field_prompt(missing)
            return f"{prefix}\n{prompt}" if prefix else prompt
        self.awaiting_confirmation = True
        self.pending_field = "consent"
        readback = self._read_back()
        return f"{prefix}\n{readback}" if prefix else readback

    def _field_prompt(self, field):
        prompts = dict(ComplaintForm.PROMPTS)
        prompts["phone"] = "What is your 10-digit phone number? You may include +91 and spaces."
        prompts["city"] = "Which city is the complaint in? This prototype is for Mumbai."
        prompts["problem_type"] = "What kind of problem is it: water supply, garbage, streetlight, or other?"
        prompts["description"] = "Please describe the problem in your own words."
        return prompts[field]

    def _repeat_prompt(self, line):
        if self.awaiting_confirmation:
            return f"{line}\nSay yes to file, say what to change, or say cancel."
        return f"{line}\n{self._field_prompt(self.pending_field)}"

    def _manual_answer(self, message):
        if self.manual_correction_fields is not None:
            return self._manual_correction_answer(message)
        if self.pending_field == "consent":
            answer = normalize_yes_no(message)
            if answer == "yes":
                self.form.set_answer("consent", "yes")
                self.confirmed = True
                self.awaiting_confirmation = False
                return "Thank you. Your yes is recorded as consent. This prototype has not filed anything."
            if answer == "no":
                return "What should I change? Say the detail to change, or say cancel."
            return self._begin_manual_correction()
        if is_dont_know(message):
            return self._handle_dont_know(self.pending_field)
        return self._save_manual_value(self.pending_field, message)

    def _manual_correction_answer(self, message):
        field = self.manual_correction_fields[self.manual_correction_index]
        if is_dont_know(message):
            self.idk_count[field] = self.idk_count.get(field, 0) + 1
            if self.idk_count[field] == 1:
                self.pending_field = field
                return (
                    f"I still need {LABELS[field]} to record the complaint correctly. Please try once more.\n"
                    + self._field_prompt(field)
                )
            if field in ("phone", "city"):
                self.stopped = True
                return f"{LABELS[field]} is required. Without it nothing can be filed. This conversation is stopped."
            self.form.set_answer(field, "unknown")
        else:
            if field == "city" and message.casefold() != CITY.casefold():
                self.pending_field = field
                return f"This prototype is for {CITY}. Which city is the complaint in?"
            try:
                self.form.set_answer(field, message)
            except ValueError as error:
                self.pending_field = field
                return f"{error}. Please answer again.\n{self._field_prompt(field)}"

        self.manual_correction_index += 1
        if self.manual_correction_index < len(self.manual_correction_fields):
            self.pending_field = self.manual_correction_fields[self.manual_correction_index]
            return self._field_prompt(self.pending_field)

        self.manual_correction_fields = None
        self.summary = build_summary(self.form.answers)
        return self._next_prompt()

    def _save_manual_value(self, field, message):
        if field == "description":
            if not message:
                self.pending_field = field
                return "Please enter a description.\n" + self._field_prompt(field)
            self.form.set_answer("description", message)
            self.summary = build_summary(self.form.answers)
        else:
            if field == "city" and message.casefold() == "unknown":
                self.pending_field = field
                return "City is required and cannot be unknown. Which city is the complaint in?"
            try:
                self.form.set_answer(field, message)
            except ValueError as error:
                self.pending_field = field
                return f"{error}. Please answer again.\n{self._field_prompt(field)}"
        self._refresh_summary()
        return self._next_prompt()

    def _refresh_summary(self):
        if "description" in self.form.answers:
            self.summary = build_summary(self.form.answers)

    def _read_back(self):
        details = []
        for field in EXTRACT_FIELDS:
            value = self.form.answers.get(field)
            if value is not None:
                details.append(f"{LABELS[field]}: {value}")
        details.append(f"{LABELS['summary']}: {self.summary}")
        return (
            "Please check these details: " + "; ".join(details)
            + ". Say yes to file, say what to change, or say cancel."
        )


def describes_immediate_danger(message):
    text = message.casefold()
    danger_phrases = (
        "danger to life", "immediate danger", "can't breathe", "cannot breathe",
        "not breathing", "unconscious", "severe bleeding", "trapped", "life threatening",
    )
    return any(phrase in text for phrase in danger_phrases)


def is_dont_know(message):
    text = message.strip(string.whitespace + string.punctuation).casefold()
    return text in ("i don't know", "i dont know", "i do not know", "don't know", "dont know")


def run_text_conversation(extractor=None):
    """Run one typed prototype complaint; no real complaint is filed."""
    startup_note = ""
    if extractor is None:
        try:
            extractor = GeminiExtractor()
        except RuntimeError:
            startup_note = "The text helper is unavailable. I will ask each detail directly."
    conversation = Slice2Conversation(extractor)
    if startup_note:
        conversation.ai_enabled = False
        print(startup_note)
    print(conversation.first_prompt)
    while not conversation.confirmed and not conversation.stopped:
        try:
            message = input("> ")
        except (EOFError, KeyboardInterrupt):
            conversation.stopped = True
            print("Conversation stopped. Nothing was filed.")
            break
        print(conversation.respond(message))
    return conversation


if __name__ == "__main__":
    run_text_conversation()
