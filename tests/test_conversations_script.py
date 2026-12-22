import unittest

from scripts.test_conversations import description_match


class ConversationScriptTests(unittest.TestCase):
    def test_description_needs_caller_text_and_one_expected_keyword(self):
        self.assertTrue(description_match(
            "the streetlight is broken and dark", "broken and dark",
            "streetlight is broken and dark since last night",
        ))
        self.assertFalse(description_match(
            "water has been brown", "water is green", "water issue in Mumbai",
        ))
        self.assertFalse(description_match(
            "water has been brown", "water is brown", "water has been brown",
        ))


if __name__ == "__main__":
    unittest.main()
