import json
import unittest
from io import BytesIO
from unittest.mock import patch

from slice2 import (
    CITY,
    MODEL_NAME,
    GeminiExtractor,
    Slice2Conversation,
    load_api_key,
    run_text_conversation,
    update_is_supported,
)


class FakeAI:
    def __init__(self, *responses):
        self.responses = list(responses)
        self.calls = []

    def extract(self, message, current_answers):
        self.calls.append((message, current_answers))
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response


def update(field, value, evidence=None):
    return {"field": field, "value": value, "evidence": evidence or value}


def reply(intent="complaint", *updates):
    return {"intent": intent, "updates": list(updates)}


def complete_updates():
    return [
        update("name", "Asha Rao"),
        update("phone", "9876543210"),
        update("city", "Mumbai"),
        update("area", "Shanti Nagar"),
        update("landmark", "Central Library"),
        update("problem_type", "water supply", "water pipe"),
        update("description", "No water since morning"),
        update("since_when", "since morning"),
    ]


COMPLETE_SENTENCE = (
    "Asha Rao, 9876543210, Mumbai, Shanti Nagar near Central Library: "
    "water pipe, no water since morning."
)


class Slice2Tests(unittest.TestCase):
    def test_extracts_every_supported_field_and_builds_summary(self):
        conversation = Slice2Conversation(FakeAI(reply("complaint", *complete_updates())))
        response = conversation.respond(COMPLETE_SENTENCE)

        self.assertEqual(conversation.form.answers["city"], CITY)
        self.assertEqual(conversation.form.answers["name"], "Asha Rao")
        self.assertEqual(conversation.form.answers["problem_type"], "water supply")
        self.assertEqual(conversation.form.answers["description"], "No water since morning")
        self.assertEqual(conversation.summary, "Water supply issue reported.")
        self.assertIn("Say yes to file, say what to change, or say cancel", response)

    def test_asks_only_for_first_missing_field(self):
        updates = [item for item in complete_updates() if item["field"] != "landmark"]
        conversation = Slice2Conversation(FakeAI(reply("complaint", *updates)))

        response = conversation.respond(COMPLETE_SENTENCE)

        self.assertEqual(conversation.pending_field, "landmark")
        self.assertEqual(response, "What nearby landmark can help locate it?")

    def test_correction_is_read_back_again(self):
        correction = reply("complaint", update("landmark", "Opposite the clinic"))
        conversation = Slice2Conversation(FakeAI(reply("complaint", *complete_updates()), correction))
        conversation.respond(COMPLETE_SENTENCE)

        response = conversation.respond("Change the landmark to Opposite the clinic")

        self.assertEqual(conversation.form.answers["landmark"], "Opposite the clinic")
        self.assertIn("Landmark: Opposite the clinic", response)
        self.assertIn("Say yes to file, say what to change, or say cancel", response)

    def test_no_alone_asks_what_to_change_without_consent(self):
        conversation = Slice2Conversation(FakeAI(reply("complaint", *complete_updates())))
        conversation.respond(COMPLETE_SENTENCE)

        response = conversation.respond("no")

        self.assertIn("What should I change?", response)
        self.assertFalse(conversation.confirmed)
        self.assertNotIn("consent", conversation.form.answers)

    def test_only_caller_yes_after_readback_sets_consent(self):
        bad_ai_update = update("consent", "yes", "yes")
        conversation = Slice2Conversation(FakeAI(reply("complaint", *complete_updates(), bad_ai_update)))
        response = conversation.respond(COMPLETE_SENTENCE)

        self.assertNotIn("consent", conversation.form.answers)
        self.assertIn("Say yes to file", response)
        confirmation = conversation.respond("Yes.")

        self.assertTrue(conversation.form.ready_to_file)
        self.assertTrue(conversation.confirmed)
        self.assertIn("has not filed anything", confirmation)

    def test_cancel_stops_without_filing(self):
        conversation = Slice2Conversation(FakeAI())

        response = conversation.respond("cancel")

        self.assertTrue(conversation.stopped)
        self.assertIn("Nothing was filed", response)
        self.assertEqual(conversation.extractor.calls, [])

    def test_other_problem_type_is_allowed(self):
        updates = complete_updates()
        updates = [update("problem_type", "other", "broken footpath") if x["field"] == "problem_type" else x for x in updates]
        conversation = Slice2Conversation(FakeAI(reply("complaint", *updates)))
        conversation.respond(COMPLETE_SENTENCE.replace("water pipe", "broken footpath"))

        self.assertEqual(conversation.form.answers["problem_type"], "other")

    def test_phone_accepts_ten_digits_with_optional_india_prefix_and_spaces(self):
        conversation = Slice2Conversation(FakeAI(reply("complaint", update("phone", "+91 98765 43210"))))
        conversation.respond("My phone is +91 98765 43210")
        self.assertEqual(conversation.form.answers["phone"], "+91 98765 43210")

        with self.assertRaises(ValueError):
            conversation.form.set_answer("phone", "12345")

    def test_invalid_model_phone_is_not_saved_and_question_repeats(self):
        conversation = Slice2Conversation(FakeAI(reply("complaint", update("phone", "12345"))))
        for field, value in (
            ("name", "Asha Rao"),
            ("city", "Mumbai"),
            ("area", "Shanti Nagar"),
            ("landmark", "Central Library"),
            ("problem_type", "water supply"),
            ("description", "No water"),
            ("since_when", "since morning"),
        ):
            conversation.form.set_answer(field, value)
        conversation.pending_field = "phone"

        response = conversation.respond("My phone is 12345")

        self.assertNotIn("phone", conversation.form.answers)
        self.assertIn("10-digit phone number", response)

    def test_unbacked_personal_location_and_time_values_are_rejected(self):
        message = "Water issue in Mumbai since today"
        for field, value in (
            ("name", "Asha Rao"),
            ("city", "Pune"),
            ("area", "Shanti Nagar"),
            ("landmark", "Central Library"),
            ("since_when", "last month"),
        ):
            with self.subTest(field=field):
                self.assertFalse(update_is_supported(update(field, value), message))

    def test_first_dont_know_asks_once_more_then_saves_unknown(self):
        conversation = Slice2Conversation(FakeAI(reply("dont_know"), reply("dont_know")))
        first = conversation.respond("I don't know")
        second = conversation.respond("I still don't know")

        self.assertIn("Please try once more", first)
        self.assertEqual(conversation.form.answers["description"], "unknown")
        self.assertEqual(conversation.pending_field, "name")
        self.assertIn("What is your name?", second)

    def test_phone_and_city_cannot_be_unknown(self):
        for field in ("phone", "city"):
            with self.subTest(field=field):
                conversation = Slice2Conversation(FakeAI(reply("dont_know"), reply("dont_know")))
                conversation.pending_field = field
                conversation.respond("I don't know")
                response = conversation.respond("I don't know")
                self.assertTrue(conversation.stopped)
                self.assertIn("required", response)
                self.assertNotIn(field, conversation.form.answers)

    def test_off_topic_reply_is_one_line_then_repeats_question(self):
        conversation = Slice2Conversation(FakeAI(reply("off_topic")))

        response = conversation.respond("Tell me a joke")

        lines = response.splitlines()
        self.assertEqual(len(lines), 2)
        self.assertEqual(lines[1], "Please describe the problem in your own words.")

    def test_danger_to_life_gives_112_and_stops_without_ai(self):
        conversation = Slice2Conversation(FakeAI())

        response = conversation.respond("Someone cannot breathe")

        self.assertIn("112", response)
        self.assertTrue(conversation.stopped)
        self.assertEqual(conversation.extractor.calls, [])

    def test_api_failure_switches_to_one_by_one_manual_mode_without_retry(self):
        ai = FakeAI(RuntimeError("service unavailable"))
        conversation = Slice2Conversation(ai)
        fallback = conversation.respond("The water has been off since morning")
        name_prompt = conversation.respond("Asha Rao")
        phone_retry = conversation.respond("bad number")

        self.assertFalse(conversation.ai_enabled)
        self.assertEqual(len(ai.calls), 1)
        self.assertIn("ask each detail directly", fallback)
        self.assertIn("What is your 10-digit phone number", name_prompt)
        self.assertIn("Phone must have 10 digits", phone_retry)
        self.assertNotIn("phone", conversation.form.answers)

    def test_readback_includes_original_description_and_english_summary(self):
        conversation = Slice2Conversation(FakeAI(reply("complaint", *complete_updates())))

        response = conversation.respond(COMPLETE_SENTENCE)

        self.assertIn("Caller description: No water since morning", response)
        self.assertIn("English summary: Water supply issue reported.", response)

    def test_rest_extractor_uses_one_model_setting_and_json_only(self):
        result = reply()
        body = {"candidates": [{"content": {"parts": [{"text": json.dumps(result)}]}}]}
        response = BytesIO(json.dumps(body).encode("utf-8"))
        extractor = GeminiExtractor(api_key="fake-key-for-test")

        with patch("slice2.urlopen", return_value=response) as fake_urlopen:
            parsed = extractor.extract("water issue", {})

        request = fake_urlopen.call_args.args[0]
        payload = json.loads(request.data)
        self.assertEqual(parsed, result)
        self.assertIn(MODEL_NAME, request.full_url)
        self.assertEqual(payload["generationConfig"]["responseMimeType"], "application/json")
        self.assertEqual(payload["generationConfig"]["responseJsonSchema"]["properties"]["updates"]["type"], "array")

    def test_terminal_flow_starts_by_asking_for_problem_description(self):
        from contextlib import redirect_stdout
        from io import StringIO

        output = StringIO()
        with patch("builtins.input", return_value="cancel"), redirect_stdout(output):
            run_text_conversation(FakeAI())

        self.assertTrue(output.getvalue().startswith("Please describe the problem in your own words."))

    def test_env_loader_reads_gemini_key_from_temp_file(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory

        with TemporaryDirectory() as directory:
            env_file = Path(directory) / ".env"
            env_file.write_text("GEMINI_API_KEY=made-up-test-value\n", encoding="utf-8")
            self.assertEqual(load_api_key(env_file), "made-up-test-value")


if __name__ == "__main__":
    unittest.main()
