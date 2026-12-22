"""Slice 2 typed complaint conversation with guarded Gemini REST extraction."""

import re
import string

from ai_provider import AIProviderError, call_ai
from form import ComplaintForm
from settings import CITY


EXTRACT_FIELDS = (
    "name", "phone", "city", "area", "landmark", "problem_type", "description", "since_when"
)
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


def normalize_landmark(value):
    """Remove caller phrasing that is not part of the landmark name."""
    value = re.sub(r"^(?:(?:near|by|at)\s+)?(?:the\s+)?", "", value.strip(), flags=re.I)
    return value.strip()


def landmark_from_message(message):
    """Extract a place following a landmark preposition from caller text."""
    match = re.search(r"\b(?:next\s+to|near|by|opposite|beside)\s+(.+)", message, re.I)
    if not match:
        return None
    place = re.split(r"[,.:]|\b(?:since|for|and|but)\b", match.group(1), maxsplit=1, flags=re.I)[0]
    place = normalize_landmark(place)
    if place and place.casefold() in message.casefold():
        return place
    return None


def summary_is_private_free(summary, answers):
    """Reject summaries that disclose the caller's accepted name or phone."""
    lowered = summary.casefold()
    name = answers.get("name", "").strip()
    if name and name.casefold() != "unknown" and name.casefold() in lowered:
        return False
    phone = re.sub(r"\D", "", answers.get("phone", ""))
    if phone and phone in re.sub(r"\D", "", summary):
        return False
    return True


def update_is_supported(update, message):
    """Return whether an update is supported by the caller's message."""
    return update_rejection_reason(update, message) is None


def update_rejection_reason(update, message):
    """Return a safe reason code when a model update is unsupported."""
    if not isinstance(update, dict):
        return "invalid update"
    field, value = update.get("field"), update.get("value")
    evidence = update.get("evidence")
    if field not in EXTRACT_FIELDS:
        return "unknown field"
    if not isinstance(value, str) or not value.strip():
        return "empty value"
    if not isinstance(evidence, str) or not evidence.strip():
        return "missing evidence"
    if evidence.casefold() not in message.casefold():
        return "evidence not in message"
    value = value.strip()
    if value.casefold() not in message.casefold():
        return "value not in message"
    if field == "problem_type":
        if value.casefold() not in ComplaintForm.PROBLEM_TYPES:
            return "unsupported problem type"
        text = message.casefold()
        if value.casefold() == "water supply":
            return None if any(word in text for word in ("water", "tap", "supply")) else "problem type not supported"
        if value.casefold() == "garbage":
            return None if any(word in text for word in ("garbage", "waste", "rubbish", "trash")) else "problem type not supported"
        if value.casefold() == "streetlight":
            return None if any(word in text for word in ("streetlight", "street light", "lamp", "light pole")) else "problem type not supported"
        return None if "other" in text else "problem type not supported"
    if field == "phone":
        return None if validate_phone(value) else "invalid phone"
    if field == "city" and value.casefold() != CITY.casefold():
        return "unsupported city"
    return None


class Slice2Conversation:
    """Manage extraction, missing answers, read-back, and caller-only consent."""

    def __init__(self, ai_function=call_ai):
        self.ai_function = ai_function
        self.form = ComplaintForm()
        self.summary = ""
        self.awaiting_confirmation = False
        self.confirmed = False
        self.stopped = False
        self.ai_enabled = ai_function is not None
        self.ai_call_count = 0
        self.ai_failure_reason = None
        self.dropped_updates = []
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
        if is_dont_know(message):
            return self._handle_dont_know(self.pending_field)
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

        if self.awaiting_confirmation and normalize_yes_no(message) not in ("yes", "no"):
            correction = self._parse_correction(message)
            if correction:
                self.form.set_answer(*correction)
                self._refresh_summary()
                return self._next_prompt()

        if normalize_yes_no(message) in ("yes", "no"):
            return self._repeat_prompt("Please answer the current question with its requested detail.")

        direct = self._direct_value(message)
        if direct is not None:
            field, value = direct
            try:
                self.form.set_answer(field, value)
            except ValueError:
                return self._repeat_prompt("That answer is not valid.")
            self._refresh_summary()
            return self._next_prompt()
        if not self.ai_enabled:
            return self._manual_answer(message)
        try:
            self.ai_call_count += 1
            result = self.ai_function(message, dict(self.form.answers))
        except RuntimeError as error:
            self.ai_enabled = False
            self.ai_failure_reason = error.reason if isinstance(error, AIProviderError) else "AI unavailable"
            if self.awaiting_confirmation:
                return self._begin_manual_correction()
            reply = self._manual_answer(message)
            return "The text helper is unavailable. I will ask each detail directly.\n" + reply

        if describes_immediate_danger(message) or (
            result["intent"] == "urgent_danger" and not is_bare_trapped(message)
        ):
            self.stopped = True
            return "Call emergency services at 112 now. This conversation is stopped."
        if result["intent"] == "off_topic":
            return self._repeat_prompt("That is outside this complaint service.")
        if result["intent"] == "question":
            return self._repeat_prompt("Please answer the current question with the requested detail.")

        asked_field = self.pending_field
        self._apply_updates(message, result["updates"])
        if "landmark" not in self.form.answers:
            landmark = landmark_from_message(message)
            if landmark:
                try:
                    self.form.set_answer("landmark", landmark)
                except ValueError:
                    pass
        candidate_summary = result.get("summary", "").strip()
        if candidate_summary and summary_is_private_free(candidate_summary, self.form.answers):
            self.summary = candidate_summary
        if result["intent"] == "dont_know":
            if asked_field == "consent":
                return "Say yes to file, say what to change, or say cancel."
            if asked_field in self.form.answers:
                return self._next_prompt()
            return self._handle_dont_know(asked_field)

        self.idk_count.pop(asked_field, None)
        return self._next_prompt()

    def _direct_value(self, message):
        value = message.strip()
        if validate_phone(value):
            return "phone", value
        if value.casefold() == CITY.casefold():
            return "city", CITY
        if value.casefold() in ComplaintForm.PROBLEM_TYPES:
            return "problem_type", value.casefold()
        return None

    def _parse_correction(self, message):
        match = re.fullmatch(r"\s*(?:change|set)\s+(name|phone|city|area|landmark|problem type|description|since when)\s+to\s+(.+?)\s*[.!]?\s*", message, re.I)
        if not match:
            return None
        field = match.group(1).casefold().replace(" ", "_")
        value = match.group(2).strip()
        if field == "phone" and not validate_phone(value):
            return None
        if field == "city" and value.casefold() != CITY.casefold():
            return None
        if field == "problem_type" and value.casefold() not in ComplaintForm.PROBLEM_TYPES:
            return None
        if field == "landmark":
            value = normalize_landmark(value)
        return field, value.casefold() if field == "problem_type" else value

    def _apply_updates(self, message, updates):
        for update in updates:
            reason = update_rejection_reason(update, message)
            field = update.get("field") if isinstance(update, dict) else None
            if reason is not None:
                safe_field = field if field in EXTRACT_FIELDS else "unknown"
                self.dropped_updates.append({"field": safe_field, "reason": reason})
                continue
            value = update["value"].strip()
            if field == "problem_type":
                value = value.casefold()
            elif field == "landmark":
                value = normalize_landmark(value)
            try:
                self.form.set_answer(field, value)
            except ValueError:
                self.dropped_updates.append({"field": field, "reason": "field validation failed"})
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
        prompts["city"] = f"Which city is the complaint in? This prototype is for {CITY}."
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
        if is_question(message):
            self.pending_field = field
            return "Please give a detail, not a question.\n" + self._field_prompt(field)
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
                value = normalize_landmark(message) if field == "landmark" else message
                self.form.set_answer(field, value)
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
        if is_dont_know(message) or is_question(message):
            self.pending_field = field
            return "Please give a detail, not a question.\n" + self._field_prompt(field)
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
                value = normalize_landmark(message) if field == "landmark" else message
                self.form.set_answer(field, value)
            except ValueError as error:
                self.pending_field = field
                return f"{error}. Please answer again.\n{self._field_prompt(field)}"
        self._refresh_summary()
        return self._next_prompt()

    def _refresh_summary(self):
        if "description" in self.form.answers and not self.summary:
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
        "not breathing", "unconscious", "severe bleeding", "life threatening",
        "fire", "electric shock", "live wire", "gas leak",
    )
    if any(phrase in text for phrase in danger_phrases):
        return True
    return re.search(r"\b(?:person|someone|somebody|child|man|woman|people)\b.{0,40}\btrapped\b|\btrapped\b.{0,40}\b(?:person|someone|somebody|child|man|woman|people)\b", text) is not None


def is_dont_know(message):
    text = message.strip(string.whitespace + string.punctuation).casefold()
    return text in ("i don't know", "i dont know", "i do not know", "don't know", "dont know")


def is_question(message):
    text = message.strip().casefold()
    return "?" in text or re.match(r"^(what|why|how|when|where|who|which|can|could|would|is|are|do|does|did)\b", text) is not None


def is_bare_trapped(message):
    text = message.casefold()
    return "trapped" in text and not re.search(
        r"\b(?:person|someone|somebody|child|man|woman|people)\b.{0,40}\btrapped\b|\btrapped\b.{0,40}\b(?:person|someone|somebody|child|man|woman|people)\b",
        text,
    )


def run_text_conversation(ai_function=call_ai):
    """Run one typed prototype complaint; no real complaint is filed."""
    conversation = Slice2Conversation(ai_function)
    print(conversation.first_prompt)
    while not conversation.confirmed and not conversation.stopped:
        try:
            message = input("> ")
        except (EOFError, KeyboardInterrupt):
            conversation.stopped = True
            print("Conversation stopped. Nothing was filed.")
            break
        print(conversation.respond(message))
    print(f"AI calls: {conversation.ai_call_count}")
    return conversation


if __name__ == "__main__":
    run_text_conversation()
