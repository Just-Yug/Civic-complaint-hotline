import unittest

from form import ComplaintForm


class ComplaintFormTests(unittest.TestCase):
    def test_empty_form_asks_for_name_first(self):
        form = ComplaintForm()

        self.assertEqual(form.next_field, "name")

    def test_filled_field_is_not_asked_again(self):
        form = ComplaintForm()
        form.set_answer("name", "Asha Rao")

        self.assertEqual(form.next_field, "phone")

    def test_rejects_unknown_problem_type(self):
        form = ComplaintForm()

        with self.assertRaises(ValueError):
            form.set_answer("problem_type", "pothole")

    def test_rejects_unclear_consent(self):
        form = ComplaintForm()

        with self.assertRaises(ValueError):
            form.set_answer("consent", "maybe")

    def test_form_is_not_ready_without_consent(self):
        form = ComplaintForm()
        self.fill_required_fields(form)
        form.clear_answer("consent")

        self.assertFalse(form.ready_to_file)
        self.assertEqual(form.next_field, "consent")

    def test_form_is_ready_only_after_clear_yes(self):
        form = ComplaintForm()
        self.fill_required_fields(form)

        self.assertTrue(form.ready_to_file)
        self.assertIsNone(form.next_field)

    @staticmethod
    def fill_required_fields(form):
        answers = {
            "name": "Asha Rao",
            "phone": "9876543210",
            "city": "Pune",
            "area": "Shanti Nagar",
            "landmark": "Near the library",
            "problem_type": "water supply",
            "description": "No water since morning",
            "since_when": "This morning",
            "consent": "yes",
        }
        for field, answer in answers.items():
            form.set_answer(field, answer)


if __name__ == "__main__":
    unittest.main()
