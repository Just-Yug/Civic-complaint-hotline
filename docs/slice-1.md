# Slice 1 report: text form logic

## Built

A Python terminal form asks for the first missing required complaint detail, validates that the problem type is water supply, garbage, or streetlight, and requires a clear `yes` for consent. It collects details only; it does not file or save a complaint.

## Files changed

- `form.py` — form fields, prompts, validation, and terminal interaction.
- `tests/test_form.py` — six automated tests for field order and consent/answer checks.
- `Context.md` — developer log entry for the Slice 1 decision.
- `docs/slice-1.md` — this report.

## Test

Command: `python -m unittest discover -s tests`

Actual output:

```text
......
----------------------------------------------------------------------
Ran 6 tests in 0.001s

OK
```

## Assumptions and unfinished work

- Required fields and the three problem types follow `Context.md`.
- Answers other than problem type and consent are checked for non-empty text only; phone-number formatting is not validated.
- There is no AI extraction, municipal form comparison, spreadsheet storage, or real filing. Those belong to later work.
