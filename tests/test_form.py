import unittest
from contextlib import redirect_stdout
from io import StringIO
from unittest.mock import patch

from form import ComplaintForm, run_text_form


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

    def test_no_variants_at_consent_stop_and_do_not_mark_form_ready(self):
        for answer in ("no", "No."):
            with self.subTest(answer=answer):
                output = StringIO()
                answers = self.completed_answers(consent=answer)

                with patch("builtins.input", side_effect=answers), redirect_stdout(output):
                    form = run_text_form()

                self.assertFalse(form.ready_to_file)
                self.assertIn("Nothing was filed", output.getvalue())
                self.assertNotIn("Please try again", output.getvalue())

    def test_yes_variants_at_consent_complete_the_form(self):
        for answer in ("yes", "Yes."):
            with self.subTest(answer=answer):
                output = StringIO()
                answers = self.completed_answers(consent=answer)

                with patch("builtins.input", side_effect=answers), redirect_stdout(output):
                    form = run_text_form()

                self.assertTrue(form.ready_to_file)
                self.assertIn("Consent was given", output.getvalue())

    def test_unclear_consent_asks_again(self):
        answers = self.completed_answers(consent="maybe") + ["yes"]
        output = StringIO()

        with patch("builtins.input", side_effect=answers), redirect_stdout(output):
            form = run_text_form()

        self.assertTrue(form.ready_to_file)
        self.assertEqual(output.getvalue().count(ComplaintForm.PROMPTS["consent"]), 2)
        self.assertIn("Please try again", output.getvalue())

    def test_ctrl_c_ends_without_a_traceback(self):
        output = StringIO()
        answers = self.completed_answers()[:-1] + [KeyboardInterrupt()]

        with patch("builtins.input", side_effect=answers), redirect_stdout(output):
            form = run_text_form()

        self.assertFalse(form.ready_to_file)
        self.assertIn("Nothing was filed", output.getvalue())

    def test_end_of_input_ends_without_a_traceback(self):
        output = StringIO()
        answers = self.completed_answers()[:-1] + [EOFError()]

        with patch("builtins.input", side_effect=answers), redirect_stdout(output):
            form = run_text_form()

        self.assertFalse(form.ready_to_file)
        self.assertIn("Nothing was filed", output.getvalue())

    @staticmethod
    def fill_required_fields(form):
        for field, answer in zip(
            ComplaintForm.REQUIRED_FIELDS,
            ComplaintFormTests.completed_answers(),
        ):
            form.set_answer(field, answer)

    @staticmethod
    def completed_answers(consent="yes"):
        return [
            "Asha Rao",
            "9876543210",
            "Pune",
            "Shanti Nagar",
            "Near the library",
            "water supply",
            "No water since morning",
            "This morning",
            consent,
        ]


if __name__ == "__main__":
    unittest.main()
