# Civic Complaint Hotline: Build Plan and Agent Instructions

Twilio Voice AI Hackathon, Track 1 · Prepared 21 December 2026

## How to use this document

Save a copy in your project folder as `Context.md`. Give it to every coding agent at the start of a chat, with the number of the one slice you want done. It is the shared context for all agents. Items marked **confirm with owner** are choices not yet made.

## Instructions for the coding agent

### Who you are working with

The owner has very little coding background and uses free AI tools with tight usage limits.

### How to explain

- Use plain English and define any technical word the first time.
- Say what you will do, and why, in two or three sentences before doing it.
- Give commands one block at a time, say where to run each, and say what success looks like.
- When something fails, ask for the exact error text and fix that one problem.

### How to work

- Do one slice at a time. Do not start the next until the owner has seen this one work.
- Before coding, give a short plan: files to change, and the test that will prove it works. Wait for a yes.
- Write the test first for the form logic. Check calls by hand.
- Never say something works unless it was run and the output checked. If you could not run it, say so.
- Prefer the cheaper path: fewer steps, small edits instead of whole-file rewrites, and manual actions (drag and drop, pasting) instead of many tool calls.
- Read only this file and the files needed for the current slice.
- Do not add features or libraries that are not listed here without asking.
- Ask a **confirm with owner** item only when you need it. State it clearly at the end of your reply.
- Check current Twilio and AI provider documentation before using a setting or model name. Do not rely on memory.

### At the end of each slice

1. List what changed and how the owner can test it.
2. Add a line to the developer log below: date, decision, reason.
3. Remind the owner to commit to GitHub and back up the main branch to Google Drive, replacing only changed files.

### Safety rules

- Never put API keys or tokens in code or GitHub. Keep them in a `.env` file that Git ignores.
- Use made-up names, addresses and numbers in all tests and demos.
- Never send anything to a real government system.
- Never claim the project is run or endorsed by any government.
- If a caller describes danger to life, tell them to call emergency services (112 in India) and do not treat it as a routine complaint.

## What we are building

A phone hotline for city residents who cannot read, type or use online forms. The caller says what is wrong. The agent asks for the missing details, reads the complaint back, files it once confirmed, and gives a reference number.

The long-term vision is one national hotline run for the government, sending each complaint to the right city office. The hackathon version is a prototype that files into a spreadsheet.

### Version one

- One city: Mumbai
- Two languages: English and Hindi (**confirm with owner**)
- Problem types: water supply, garbage, streetlight, other
- Status check by reference number
- Repeat complaints grouped

Not in version one: state-wide coverage, client logins, real government links, photos, payments.

### How it differs from Samadhan Didi

Samadhan Didi is the government’s voice chatbot on its CPGRAMS grievance portal. Our angle: an ordinary phone call with no internet, questions built for street-level city problems, and grouping of repeat reports. Check what it currently offers before claiming any of this publicly.

## The call

1. Greet, say this is a prototype, and ask which language.
2. Ask: new complaint, or check an old one?
3. Let the caller describe the problem in their own words.
4. Ask only for what is still missing, one question at a time.
5. Read the whole complaint back and ask if it is right.
6. Apply corrections and read the changed part again.
7. Ask the caller to say yes to file, say what to change, or say cancel. Only the caller’s clear yes after read-back is consent. Saving and reference numbers are Slice 4; do not claim a complaint was filed in Slice 2.

### Form fields

Checked the Brihanmumbai Municipal Corporation’s civic-complaint information for Mumbai. Its dynamic registration form timed out in the available page copy, so retain the project fields below and require values to come from the caller’s words.

| Field | Required | Note |
| --- | --- | --- |
| Name | Yes |  |
| Phone number | Yes | From the call; confirm it |
| City | Yes |  |
| Area or ward | Yes | Ward number optional |
| Landmark | Yes | Easier than a full address |
| Problem type | Yes | Water supply, garbage, streetlight, other |
| Description | Yes | Caller’s own words, plus a short English summary |
| Since when | Yes |  |
| Urgency | No | Set by simple rules |
| Consent to file | Yes | Must be a clear yes |

## How it is put together

| Part | Job | Choice |
| --- | --- | --- |
| Twilio number | Receives the call | A number the hackathon credit can buy |
| Conversation Relay | Speech to text, text to speech, interruptions | Required hackathon technology |
| Our server | Holds the form and decides the next question | Python, starting from Twilio’s Gemini starter |
| AI model | Pulls details out of speech and words the replies | Gemini Flash-Lite free tier for text; confirm active project limits in AI Studio |
| Google Sheet | Stores complaints | Written to through a small Google Apps Script web address |
| ngrok | Lets Twilio reach your computer during development | Free tier to start |

The code, not the AI, keeps the list of fields and decides what is still missing. Gemini returns JSON only; code checks every value against caller words before saving it. The AI never sets consent. A complaint is filed only after the caller confirms; actual saving is Slice 4.

### Spreadsheet

- **Complaints tab:** reference, time, city, area, landmark, type, summary, since when, urgency, status, group ID.
- **Private tab:** reference, name, phone number. Share only with the owner.
- **Grouping:** same city, area, landmark and type, while still open, gets the same group ID. Count the reports in each group.

## Build slices

Each slice is done only when its check passes.

### Slice 0: accounts and access (today, 21 December)

- [ ] Join the hackathon on Devpost.
- [ ] Create a Twilio account and submit the promo code request. Codes are not fulfilled from 23 December to 4 January.
- [ ] Create a GitHub account and a public repository with an open source licence.
- [ ] Get a Gemini API key.

Check: all four exist. A trial account does not include Conversation Relay, so Slices 3 onward may wait for the code. Slices 1 and 2 need no Twilio.

### Slice 1: form logic in text

- [ ] Build the field list, find the next missing field, and validate answers.
- [ ] Tests: an empty form asks for the first field; a filled field is not asked again; nothing files without consent.

Check: tests pass, and you can complete a complaint by typing.

### Slice 2: AI understanding in text

- [ ] Use Python standard-library `urllib` with `GEMINI_API_KEY` from `.env` and one model setting for the current free Flash-Lite model.
- [ ] Extract every explicit field in the caller’s sentence; use exact caller-word evidence and validate phone as 10 digits with optional `+91` and spaces.
- [ ] Ask only for missing fields, one at a time. Accept water supply, garbage, streetlight, or other without forcing a category.
- [ ] Keep the caller’s description and add a short English summary.
- [ ] Handle corrections, off-topic remarks, “I don’t know”, cancel, and danger to life. If AI fails or reaches its limit, switch to manual one-field-at-a-time questions without retrying.
- [ ] Read all details back. Only a caller’s clear yes after read-back is consent; saving is not part of Slice 2.
- [ ] Keep unit tests offline with a fake AI. Add a separate script for ten fictional conversations using the real model, spaced to respect free limits, and print expected and actual fields.
- AI network requests live only in `ai_provider.py` behind `call_ai()`. Form logic uses code for clear yes/no, cancel, danger, direct field answers, and simple corrections; it calls AI only for initial extraction or answers it cannot classify locally. Conversation call counts are displayed in terminal runs and per case in the live script.

Check: existing tests pass; fake-AI tests cover the rules; the separate ten-case model script shows expected and actual values without real personal details.

### Slice 3: phone call

- [ ] Run the starter unchanged and make one call.
- [ ] Connect the form logic.
- [ ] Test interrupting the agent mid-sentence.

Check: one full English complaint by phone.

### Slice 4: spreadsheet

- [ ] Add one row per confirmed complaint with a unique reference number.
- [ ] Keep names and numbers in the private tab.
- [ ] If saving fails, tell the caller honestly and do not give a reference number.

Check: the row appears during the call.

### Slice 5: second language

- [ ] Configure it in Conversation Relay and test names, places and numbers.

Check: a full complaint in Hindi, with an English summary in the sheet.

### Slice 6: status and grouping

- [ ] Look up status by reference number, only from the phone that filed it.
- [ ] Group repeat complaints.

Check: two reports of one broken pipe show as one group of two.

### Slice 7: submission

- [ ] README with setup steps, plus a licence visible on the repository page.
- [ ] Text description and an optional architecture diagram.
- [ ] Public YouTube video under 3 minutes showing a live call, with no third-party music or trademarks.
- [ ] English translation of any Hindi in the video and materials.
- [ ] Phone number on the submission form.

## Dates and judging

| Date | Event |
| --- | --- |
| 22 December | Last day before the promo code pause |
| 4 January | Aim: Slices 1 and 2 done |
| 17 January | Aim: all features done; stop adding |
| 22 January | Promo request closes (12:00 pm Pacific) |
| 26 January, 6:30 am IST | Submission closes |
| 4 to 17 February (IST) | Judging |

Five criteria count equally: use of Twilio and AI, how natural the call feels, real impact, originality, and presentation.

The rules require a phone number judges can dial, or a way to call a judge’s number. A browser-only demo is not enough. Promo codes expire on 25 January (Pacific), so **confirm with the organisers** how to keep the number and server working through judging.

## Demo story

A resident calls in Hindi about a broken water pipe, corrects the landmark halfway through, confirms, and gets a reference number. The row appears in the sheet. A second caller reports the same pipe, and the count rises to two.

## Models and usage limits

- Claude’s free plan has Sonnet 5.5 and Haiku 5.5. It does not include Claude Code or Sonnet 5.
- Use Haiku 5.5 for normal coding. Switch to Sonnet 5.5 when Haiku fails twice on the same problem, or for a review of a finished slice.
- Start a new chat for each slice and attach only this file and the needed code files.
- Claude chat limits reset over time; when you hit one, test by hand or prepare the next slice.
- Your Claude plan does not pay for the AI model the hotline itself calls.

## Risks

| Risk | What to do |
| --- | --- |
| Promo code arrives in January | Build Slices 1 and 2 first |
| No affordable Indian number | Use a number that works for judges; present a local toll-free number as future rollout |
| Speech recognition gets place names wrong | Read back and let the caller correct; add hints |
| Free AI limits run out | Test in text with few calls; keep prompts short |
| Your computer sleeps during judging | Move the server to always-on hosting before submitting |
| Project grows too big | Cut Slice 6 grouping last, status lookup first |

## Developer log

| Date | Decision | Reason |
| --- | --- | --- |
| 21 December 2026 | Track 1, civic complaint hotline | Clear group helped; manageable for a beginner |
| 21 December 2026 | Spreadsheet in place of a government system | Safe to demo and easy to view |
| 21 December 2026 | Slice 1 uses a Python text form with explicit consent | Keeps required-field flow deterministic and prevents filing without a clear yes |
| 22 December 2026 | Slice 2 keeps Gemini behind `ai_provider.call_ai()` and handles simple answers in code | Provider and model changes stay in one module; fake tests count AI calls, while ten fictional live checks report per-case counts |

## Twilio setup: who does what

**The coding agent does:** all the code, including receiving the caller’s words as text from Conversation Relay, sending replies back, connecting the AI model, saving to the sheet, and pointing the Twilio number at the server (using the Twilio CLI or a short script).

**The owner does, by hand:** creating accounts, accepting terms, redeeming the promo code, buying or approving a number, and pasting keys into `.env`. Never paste keys into a chat.

The agent asks before any step that spends credit, and explains each command before it is run.
