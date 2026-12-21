"""Text based required-field logic for a civic complaint."""

import string
import re


def _normalize_yes_no(answer):
    """Remove surrounding spaces and ASCII punctuation before comparing consent."""
    return answer.strip(string.whitespace + string.punctuation).casefold()


class ComplaintForm:
    """Collect complaint details and require explicit filing consent."""

    REQUIRED_FIELDS = (
        "name",
        "phone",
        "city",
        "area",
        "landmark",
        "problem_type",
        "description",
        "since_when",
        "consent",
    )
    PROBLEM_TYPES = ("water supply", "garbage", "streetlight", "other")
    PROMPTS = {
        "name": "What is your name?",
        "phone": "What phone number should we use?",
        "city": "Which city is the complaint about?",
        "area": "Which area or ward is it in?",
        "landmark": "What nearby landmark can help locate it?",
        "problem_type": "What kind of problem is it: water supply, garbage, streetlight, or other?",
        "description": "Please describe the problem.",
        "since_when": "Since when has this been happening?",
        "consent": "Do you clearly agree to file this complaint? Please say yes.",
    }

    def __init__(self):
        self.answers = {}

    @property
    def next_field(self):
        """Return the first required field without a valid answer."""
        for field in self.REQUIRED_FIELDS:
            if field not in self.answers:
                return field
        return None

    @property
    def next_prompt(self):
        """Return the next question, or None when all required answers exist."""
        field = self.next_field
        return self.PROMPTS[field] if field is not None else None

    @property
    def ready_to_file(self):
        """Filing is allowed only when every required field, including consent, exists."""
        return self.next_field is None and self.answers.get("consent") == "yes"

    def set_answer(self, field, answer):
        """Save a non-empty answer after applying field-specific checks."""
        if field not in self.REQUIRED_FIELDS:
            raise ValueError(f"Unknown field: {field}")
        if not isinstance(answer, str) or not answer.strip():
            raise ValueError(f"{field} cannot be empty")

        value = answer.strip()
        if field == "phone":
            compact_phone = value.replace(" ", "")
            if compact_phone.startswith("+91"):
                compact_phone = compact_phone[3:]
            if not re.fullmatch(r"[0-9]{10}", compact_phone):
                raise ValueError("Phone must have 10 digits, with optional +91 and spaces")
        elif field == "problem_type" and value.casefold() != "unknown":
            value = value.casefold()
            if value not in self.PROBLEM_TYPES:
                options = ", ".join(self.PROBLEM_TYPES)
                raise ValueError(f"Choose one of: {options}")
        elif field == "consent":
            value = _normalize_yes_no(value)
            if value != "yes":
                raise ValueError("Consent must be a clear yes")
            value = "yes"

        self.answers[field] = value

    def clear_answer(self, field):
        """Remove an answer so the form will ask for it again."""
        if field not in self.REQUIRED_FIELDS:
            raise ValueError(f"Unknown field: {field}")
        self.answers.pop(field, None)


def run_text_form():
    """Collect one complaint in the terminal, asking one question at a time."""
    form = ComplaintForm()
    while not form.ready_to_file:
        field = form.next_field
        print(form.PROMPTS[field])
        try:
            answer = input("> ")
        except (EOFError, KeyboardInterrupt):
            print("Input stopped. Nothing was filed. Goodbye.")
            return form

        if field == "consent" and _normalize_yes_no(answer) == "no":
            print("Understood. Nothing was filed. Goodbye.")
            return form

        try:
            form.set_answer(field, answer)
        except ValueError as error:
            print(f"Please try again: {error}")

    print("Complaint details collected. Consent was given; this prototype has not filed it.")
    return form


if __name__ == "__main__":
    run_text_form()
