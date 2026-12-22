import json
import unittest
from io import BytesIO
from urllib.error import HTTPError
from unittest.mock import patch

from ai_provider import AIProviderError, call_ai


class AIProviderTests(unittest.TestCase):
    def response(self, result=None, finish_reason="STOP"):
        result = result or {
            "intent": "complaint", "updates": [], "summary": "Water issue reported."
        }
        body = {"candidates": [{"finishReason": finish_reason, "content": {
            "parts": [{"text": json.dumps(result)}]
        }}]}
        return BytesIO(json.dumps(body).encode("utf-8"))

    def provider_patches(self, urlopen_side_effect):
        return (
            patch("ai_provider.Path.exists", return_value=True),
            patch("ai_provider.Path.read_text", return_value="GEMINI_API_KEY=fake-test-key"),
            patch("ai_provider.urlopen", side_effect=urlopen_side_effect),
        )

    def test_429_waits_twenty_seconds_and_retries_once(self):
        rate_limit = HTTPError("https://example.invalid", 429, "limited", None, BytesIO())
        patches = self.provider_patches([rate_limit, self.response()])
        with patches[0], patches[1], patches[2] as request, patch("ai_provider.time.sleep") as sleep:
            result = call_ai("water issue", {})
        self.assertEqual(result["intent"], "complaint")
        self.assertEqual(request.call_count, 2)
        sleep.assert_called_once_with(20)
        rate_limit.close()

    def test_non_429_http_error_is_not_retried(self):
        error = HTTPError("https://example.invalid", 500, "server error", None, BytesIO())
        patches = self.provider_patches([error])
        with patches[0], patches[1], patches[2] as request:
            with self.assertRaises(AIProviderError) as raised:
                call_ai("water issue", {})
        self.assertEqual(raised.exception.reason, "HTTP 500")
        self.assertEqual(request.call_count, 1)
        error.close()

    def test_503_waits_two_seconds_and_retries_once(self):
        unavailable = HTTPError("https://example.invalid", 503, "unavailable", None, BytesIO())
        patches = self.provider_patches([unavailable, self.response()])
        with patches[0], patches[1], patches[2] as request, patch("ai_provider.time.sleep") as sleep:
            result = call_ai("water issue", {})
        self.assertEqual(result["intent"], "complaint")
        self.assertEqual(request.call_count, 2)
        sleep.assert_called_once_with(2)
        unavailable.close()

    def test_second_503_fails_without_a_third_request(self):
        first = HTTPError("https://example.invalid", 503, "unavailable", None, BytesIO())
        second = HTTPError("https://example.invalid", 503, "unavailable", None, BytesIO())
        patches = self.provider_patches([first, second])
        with patches[0], patches[1], patches[2] as request, patch("ai_provider.time.sleep") as sleep:
            with self.assertRaises(AIProviderError) as raised:
                call_ai("water issue", {})
        self.assertEqual(raised.exception.reason, "HTTP 503")
        self.assertEqual(request.call_count, 2)
        sleep.assert_called_once_with(2)
        first.close()
        second.close()

    def test_reply_cut_off_has_safe_reason(self):
        patches = self.provider_patches([self.response(finish_reason="MAX_TOKENS")])
        with patches[0], patches[1], patches[2]:
            with self.assertRaises(AIProviderError) as raised:
                call_ai("water issue", {})
        self.assertEqual(raised.exception.reason, "reply cut off")


if __name__ == "__main__":
    unittest.main()
