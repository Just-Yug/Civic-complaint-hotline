"""Run made-up single-sentence cases against the configured Gemini model.

From the repository folder run: python scripts/test_conversations.py
Requests are separated by 15 seconds. The script stops on an API error and never
prints the key. It does not file complaints.
"""

import json
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from slice2 import Slice2Conversation  # noqa: E402


CASES = [
    (
        "Asha Rao, phone 9876543210, Mumbai, Shanti Nagar near Central Library: "
        "water supply issue, no tap water in the building since this morning.",
        {"name": "Asha Rao", "phone": "9876543210", "city": "Mumbai", "area": "Shanti Nagar",
         "landmark": "Central Library", "problem_type": "water supply",
         "description": "no tap water in the building", "since_when": "since this morning"},
    ),
    (
        "Ravi Mehta's phone is 9988776655; Mumbai, Dadar East by the post office: "
        "garbage problem, waste has not been collected since Monday.",
        {"name": "Ravi Mehta", "phone": "9988776655", "city": "Mumbai", "area": "Dadar East",
         "landmark": "the post office", "problem_type": "garbage",
         "description": "waste has not been collected", "since_when": "since Monday"},
    ),
    (
        "I am Neha Shah, 9123456780, in Mumbai's Andheri West near Green Park: "
        "the streetlight is broken and dark since last night.",
        {"name": "Neha Shah", "phone": "9123456780", "city": "Mumbai", "area": "Andheri West",
         "landmark": "Green Park", "problem_type": "streetlight",
         "description": "the streetlight is broken and dark", "since_when": "since last night"},
    ),
    (
        "My name is Imran Khan and number 9001122334; Mumbai, Kurla West, near Noor School. "
        "Other problem: a footpath tile is loose, since yesterday afternoon.",
        {"name": "Imran Khan", "phone": "9001122334", "city": "Mumbai", "area": "Kurla West",
         "landmark": "Noor School", "problem_type": "other",
         "description": "a footpath tile is loose", "since_when": "since yesterday afternoon"},
    ),
    (
        "Pooja Nair, phone 9191919191, Mumbai, Chembur Camp near the water tank: "
        "water supply issue, low pressure in the taps since Tuesday.",
        {"name": "Pooja Nair", "phone": "9191919191", "city": "Mumbai", "area": "Chembur Camp",
         "landmark": "the water tank", "problem_type": "water supply",
         "description": "low pressure in the taps", "since_when": "since Tuesday"},
    ),
    (
        "I am Dev Patel, 9876501234, Mumbai, Byculla East near the market. Garbage is piling up "
        "outside the lane and has been there for three days.",
        {"name": "Dev Patel", "phone": "9876501234", "city": "Mumbai", "area": "Byculla East",
         "landmark": "the market", "problem_type": "garbage",
         "description": "Garbage is piling up outside the lane", "since_when": "for three days"},
    ),
    (
        "Farah Ali, 9812345670, Mumbai, Vikhroli Park Site, near the bus stop: streetlight issue, "
        "the light keeps flickering since Friday evening.",
        {"name": "Farah Ali", "phone": "9812345670", "city": "Mumbai", "area": "Vikhroli Park Site",
         "landmark": "the bus stop", "problem_type": "streetlight",
         "description": "the light keeps flickering", "since_when": "since Friday evening"},
    ),
    (
        "My name is Karan Das, number 9898989898; Mumbai, Bandra Reclamation near the clinic. "
        "Other issue: a drain cover is loose, noticed this afternoon.",
        {"name": "Karan Das", "phone": "9898989898", "city": "Mumbai", "area": "Bandra Reclamation",
         "landmark": "the clinic", "problem_type": "other",
         "description": "a drain cover is loose", "since_when": "this afternoon"},
    ),
    (
        "Sana Sheikh, phone 9765432109, Mumbai, Malad East near the community hall: water supply "
        "problem, water has been brown since yesterday.",
        {"name": "Sana Sheikh", "phone": "9765432109", "city": "Mumbai", "area": "Malad East",
         "landmark": "the community hall", "problem_type": "water supply",
         "description": "water has been brown", "since_when": "since yesterday"},
    ),
    (
        "I am Arjun Rao, 9112233445, Mumbai, Sion Koliwada near the library: garbage issue, "
        "bins are overflowing since Sunday morning.",
        {"name": "Arjun Rao", "phone": "9112233445", "city": "Mumbai", "area": "Sion Koliwada",
         "landmark": "the library", "problem_type": "garbage",
         "description": "bins are overflowing", "since_when": "since Sunday morning"},
    ),
    (
        "I am Meera Joshi, 9000011111, Mumbai, Bandra Reclamation near Hill View School: "
        "Other issue, a footpath tile is broken since Monday morning.",
        {"name": "Meera Joshi", "phone": "9000011111", "city": "Mumbai",
         "area": "Bandra Reclamation", "landmark": "Hill View School",
         "problem_type": "other", "description": "a footpath tile is broken",
         "since_when": "since Monday morning"},
    ),
]

EXACT_FIELDS = ("name", "phone", "city", "area", "problem_type")
KEYWORD_FIELDS = ("landmark", "description", "since_when")
STOPWORDS = {"a", "an", "the", "near", "by", "at", "since", "for", "of", "in", "on", "and", "is"}


def keywords_match(expected, actual):
    expected_words = {
        word.casefold() for word in re.findall(r"\w+", expected)
        if word.casefold() not in STOPWORDS
    }
    actual_words = {word.casefold() for word in re.findall(r"\w+", actual)}
    return expected_words <= actual_words


def description_match(expected, actual, caller_message):
    expected_words = {
        word.casefold() for word in re.findall(r"\w+", expected)
        if word.casefold() not in STOPWORDS
    }
    actual_words = [word.casefold() for word in re.findall(r"\w+", actual)]
    caller_words = [word.casefold() for word in re.findall(r"\w+", caller_message)]
    text_is_from_caller = any(
        caller_words[start:start + len(actual_words)] == actual_words
        for start in range(len(caller_words) - len(actual_words) + 1)
    ) if actual_words else False
    shares_expected_keyword = bool(expected_words & set(actual_words))
    return text_is_from_caller and shares_expected_keyword


def run():
    passed = 0
    total_ai_calls = 0
    for index, (message, expected) in enumerate(CASES, start=1):
        try:
            conversation = Slice2Conversation()
            conversation.respond(message)
        except RuntimeError:
            print(f"Case {index}: API failed. Stopped without retrying.")
            return 1
        if not conversation.ai_enabled and conversation.ai_failure_reason:
            print(f"Case {index}: manual fallback ({conversation.ai_failure_reason})")

        actual = dict(conversation.form.answers)
        total_ai_calls += conversation.ai_call_count
        actual["summary"] = conversation.summary
        failed_checks = [
            field for field in EXACT_FIELDS if actual.get(field) != expected[field]
        ]
        failed_checks.extend(
            field for field in ("landmark", "since_when")
            if not keywords_match(expected[field], actual.get(field, ""))
        )
        if not description_match(expected["description"], actual.get("description", ""), message):
            failed_checks.append("description")
        passed += int(not failed_checks)
        print(f"Case {index}")
        print("Expected:", json.dumps(expected, ensure_ascii=False))
        print("Actual:  ", json.dumps(actual, ensure_ascii=False))
        print("Actual summary:  ", actual["summary"])
        print("Failed checks:", ", ".join(failed_checks) if failed_checks else "none")
        dropped = conversation.dropped_updates
        if dropped:
            safe_notes = ", ".join(f"{item['field']}: {item['reason']}" for item in dropped)
            print("Dropped updates:", safe_notes)
        else:
            print("Dropped updates: none")
        print(f"AI calls: {conversation.ai_call_count}")
        if index < len(CASES):
            time.sleep(15)

    print(f"Matched fields in {passed} of {len(CASES)} made-up conversations.")
    print(f"Total AI calls: {total_ai_calls}")
    return 0 if passed == len(CASES) else 1


if __name__ == "__main__":
    raise SystemExit(run())
