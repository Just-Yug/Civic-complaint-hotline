import unittest

from slice2 import Slice2Conversation, landmark_from_message, normalize_landmark, update_is_supported


class FakeAI:
    def __init__(self, *responses):
        self.responses = list(responses)
        self.calls = []

    def __call__(self, message, current_answers):
        self.calls.append((message, current_answers))
        result = self.responses.pop(0)
        if isinstance(result, Exception):
            raise result
        return result


def update(field, value, evidence=None):
    return {"field": field, "value": value, "evidence": evidence or value}


def result(*updates, intent="complaint", summary="Water supply has been unavailable since morning."):
    return {"intent": intent, "updates": list(updates), "summary": summary}


COMPLETE = "Asha Rao, 9876543210, Mumbai, Shanti Nagar near Central Library: water supply issue, water pipe, no water since morning."
ALL = [
    update("name", "Asha Rao"), update("phone", "9876543210"),
    update("city", "Mumbai"), update("area", "Shanti Nagar"),
    update("landmark", "Central Library"), update("problem_type", "water supply", "water pipe"),
    update("description", "no water since morning"), update("since_when", "since morning"),
]


class Slice2Tests(unittest.TestCase):
    def test_initial_description_uses_one_ai_call_and_extracts_supported_fields(self):
        ai = FakeAI(result(*ALL))
        conversation = Slice2Conversation(ai)
        response = conversation.respond(COMPLETE)
        self.assertEqual(conversation.form.answers["name"], "Asha Rao")
        self.assertEqual(conversation.form.answers["problem_type"], "water supply")
        self.assertEqual(conversation.ai_call_count, 1)
        self.assertIn("Say yes to file", response)
        self.assertEqual(conversation.summary, "Water supply has been unavailable since morning.")

    def test_summary_with_name_or_phone_is_rejected_for_fallback(self):
        for private_summary in (
            "Asha Rao reported a water issue.",
            "Water issue reported at 9876543210.",
        ):
            with self.subTest(summary=private_summary):
                ai = FakeAI(result(*ALL, summary=private_summary))
                conversation = Slice2Conversation(ai)
                conversation.respond(COMPLETE)
                self.assertEqual(conversation.summary, "Water supply issue reported.")

    def test_landmark_leading_location_words_are_removed(self):
        cases = (
            ("near the Central Library", "Central Library"),
            ("by the post office", "post office"),
            ("at the water tank", "water tank"),
            ("the clinic", "clinic"),
        )
        for raw, cleaned in cases:
            with self.subTest(raw=raw):
                self.assertEqual(normalize_landmark(raw), cleaned)

    def test_landmark_phrase_fallback_stops_at_colon(self):
        ai = FakeAI(result(update("description", "Garbage was not collected")))
        conversation = Slice2Conversation(ai)
        conversation.respond("Garbage was not collected by the post office: since Monday")
        self.assertEqual(conversation.form.answers["landmark"], "post office")

    def test_landmark_stays_missing_without_a_location_phrase(self):
        ai = FakeAI(result(update("description", "A footpath is broken")))
        conversation = Slice2Conversation(ai)
        conversation.respond("A footpath is broken since Monday")
        self.assertNotIn("landmark", conversation.form.answers)
        self.assertIsNone(landmark_from_message("A footpath is broken since Monday"))

    def test_only_exact_phone_city_and_problem_type_are_direct(self):
        ai = FakeAI(result(update("description", "water is off")))
        conversation = Slice2Conversation(ai)
        conversation.respond("Water is off")
        before = conversation.ai_call_count
        conversation.respond("garbage")
        conversation.respond("Mumbai")
        conversation.respond("+91 98765 43210")
        self.assertEqual(conversation.ai_call_count, before)
        self.assertEqual(conversation.form.answers["problem_type"], "garbage")
        self.assertEqual(conversation.form.answers["city"], "Mumbai")
        self.assertEqual(conversation.form.answers["phone"], "+91 98765 43210")

    def test_clean_name_and_question_or_off_topic_markers(self):
        ai = FakeAI(result(update("name", "Asha Rao")),
                    result(intent="question", summary=""),
                    result(intent="off_topic", summary=""))
        conversation = Slice2Conversation(ai)
        conversation.respond("My name is Asha Rao")
        self.assertEqual(conversation.form.answers["name"], "Asha Rao")
        conversation.pending_field = "area"
        self.assertNotIn("area", conversation.form.answers)
        self.assertIn("current question", conversation.respond("What is your name?"))
        self.assertNotIn("area", conversation.form.answers)
        self.assertIn("outside this complaint", conversation.respond("Tell me a joke"))
        self.assertNotIn("area", conversation.form.answers)

    def test_direct_missing_answer_does_not_call_ai(self):
        ai = FakeAI(result(update("description", "water is off")), result(update("name", "Asha Rao")))
        conversation = Slice2Conversation(ai)
        conversation.respond("Water is off")
        self.assertEqual(conversation.pending_field, "name")
        before = conversation.ai_call_count
        conversation.respond("My name is Asha Rao")
        self.assertEqual(conversation.form.answers["name"], "Asha Rao")
        self.assertEqual(conversation.ai_call_count, before + 1)

    def test_simple_correction_does_not_call_ai_and_reads_back(self):
        ai = FakeAI(result(*ALL))
        conversation = Slice2Conversation(ai)
        conversation.respond(COMPLETE)
        response = conversation.respond("Change landmark to Opposite clinic")
        self.assertEqual(conversation.form.answers["landmark"], "Opposite clinic")
        self.assertEqual(conversation.ai_call_count, 1)
        self.assertIn("Opposite clinic", response)

    def test_unclear_correction_uses_ai(self):
        ai = FakeAI(result(*ALL), result(update("landmark", "near the clinic", "near the clinic")))
        conversation = Slice2Conversation(ai)
        conversation.respond(COMPLETE)
        conversation.respond("Actually the clinic nearby")
        self.assertEqual(conversation.ai_call_count, 2)

    def test_no_alone_does_not_set_consent(self):
        conversation = Slice2Conversation(FakeAI(result(*ALL)))
        conversation.respond(COMPLETE)
        self.assertIn("What should I change", conversation.respond("no"))
        self.assertNotIn("consent", conversation.form.answers)

    def test_yes_after_readback_sets_consent(self):
        conversation = Slice2Conversation(FakeAI(result(*ALL)))
        conversation.respond(COMPLETE)
        conversation.respond("Yes.")
        self.assertTrue(conversation.form.ready_to_file)

    def test_cancel_and_danger_are_code_only(self):
        ai = FakeAI()
        canceled = Slice2Conversation(ai)
        self.assertIn("Nothing was filed", canceled.respond("cancel"))
        danger = Slice2Conversation(ai)
        self.assertIn("112", danger.respond("Someone cannot breathe"))
        self.assertEqual(ai.calls, [])

    def test_invalid_phone_keeps_question_and_direct_valid_phone_needs_no_ai(self):
        ai = FakeAI(result(update("description", "water is off")), result())
        conversation = Slice2Conversation(ai)
        conversation.respond("Water is off")
        for field, value in (("name", "Asha"), ("city", "Mumbai"), ("area", "Dadar"),
                             ("landmark", "Library"), ("problem_type", "garbage"),
                             ("since_when", "today")):
            conversation.form.set_answer(field, value)
        conversation.pending_field = "phone"
        response = conversation.respond("bad")
        self.assertIn("10-digit phone", response)
        calls = conversation.ai_call_count
        conversation.respond("+91 98765 43210")
        self.assertEqual(conversation.ai_call_count, calls)

    def test_off_topic_requires_ai_and_repeats_question(self):
        conversation = Slice2Conversation(FakeAI(result(intent="off_topic")))
        reply = conversation.respond("Tell me a joke")
        self.assertEqual(len(reply.splitlines()), 2)

    def test_ai_failure_falls_back_and_counts_attempt(self):
        ai = FakeAI(RuntimeError("offline"))
        conversation = Slice2Conversation(ai)
        conversation.respond("What is your name?")
        self.assertEqual(conversation.ai_call_count, 1)
        self.assertFalse(conversation.ai_enabled)
        self.assertNotIn("description", conversation.form.answers)
        first_idk = conversation.respond("I don't know")
        self.assertIn("Please try once more", first_idk)
        self.assertNotIn("I don't know", conversation.form.answers.values())
        conversation.respond("I don't know")
        self.assertNotIn("I don't know", conversation.form.answers.values())

    def test_danger_phrases_and_trapped_requires_person(self):
        for phrase in ("fire in the building", "electric shock", "live wire", "gas leak",
                       "a person is trapped in the room"):
            with self.subTest(phrase=phrase):
                ai = FakeAI()
                conversation = Slice2Conversation(ai)
                self.assertIn("112", conversation.respond(phrase))
                self.assertEqual(ai.calls, [])
        ai = FakeAI(result(intent="urgent_danger", summary=""))
        conversation = Slice2Conversation(ai)
        self.assertNotIn("112", conversation.respond("the storage box is trapped"))

    def test_model_updates_require_value_and_evidence_but_allow_long_evidence(self):
        self.assertFalse(update_is_supported(update("area", "Shanti Nagar"), "Water in Mumbai"))
        long_quote = "one two three four five six seven eight nine"
        self.assertTrue(update_is_supported(
            update("area", "Shanti Nagar", long_quote), f"Shanti Nagar {long_quote}"
        ))

    def test_dropped_updates_record_only_field_and_safe_reason(self):
        ai = FakeAI(result(
            update("area", "Shanti Nagar", "Mumbai"),
            update("description", "Water is off", "this morning"),
        ))
        conversation = Slice2Conversation(ai)
        conversation.respond("Mumbai. Water is off")
        self.assertEqual(conversation.dropped_updates, [
            {"field": "area", "reason": "value not in message"},
            {"field": "description", "reason": "evidence not in message"},
        ])

    def test_manual_fallback_records_only_safe_provider_reason(self):
        ai = FakeAI(RuntimeError("do not expose caller words or keys"))
        conversation = Slice2Conversation(ai)
        conversation.respond("Asha Rao")
        self.assertEqual(conversation.ai_failure_reason, "AI unavailable")


if __name__ == "__main__":
    unittest.main()
