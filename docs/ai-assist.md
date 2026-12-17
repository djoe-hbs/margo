# AI assist (Google Gemini)

AI assist is optional. It adds a rule group for checks that need judgement rather than a fixed pattern. Margo
works fully without it.

<img src="images/margo-ai-dark.png" alt="A Gemini suggestion paused for review in the dark theme" width="760">

## Setup

1. Get an API key at <https://aistudio.google.com/apikey>.
2. In Margo, open ⚙ **Settings › AI assist · Gemini** and switch it on.
3. Paste the key, then click **Test keys**. You can add more keys as fallbacks.
4. Type a model name or pick one from the suggestions (default `gemini-3.5-flash-lite`).

The **AI assist (Gemini)** group then appears in the rule list. All AI rules are off by default.

## AI rules

| Rule | What Gemini checks |
|---|---|
| AI-COLON (1.16) | Lowercase after a colon, telling proper nouns apart without a word list |
| AI-TITLES (4.1) | Titles of books, journals, films and ships that should be italic |
| AI-NUMSTART (2.14) | Rewords sentences that start with a numeral |
| AI-INCL (0.7) | Inclusive language in context: makes the change and asks the author to confirm |
| AI-GENE (14.5.25) | Gene (italic) and protein (roman) mix-ups: author query |
| AI-GRAMMAR | Grammar slips and typos, with minimal corrections |
| AI-PARALLEL | Faulty parallel structure in lists and series |

## How suggestions are handled

- **Always reviewed.** Every AI suggestion pauses for Accept, Skip or Edit, even in **Don't ask** mode.
- **Checked before you see them.** A suggestion is dropped (and noted in the Console) if:
  - its quoted text isn't found in the paragraph;
  - it changes more than the rule allows;
  - it is a query the copyeditor doesn't want, such as asking for references or expansions.
- **Batched.** The selected AI checks share one request per ~7,000 characters, and answers are reused, so
  **Preview** followed by **Apply** calls Gemini once.
- **Resilient.** If an answer is blocked, cut off or malformed, the batch is split to isolate the problem
  paragraph. That paragraph is skipped and the rest of the run carries on.

## Keys and fallback

- Keys are tried from top to bottom.
- A **rejected** key is skipped for the rest of the session.
- A key that hits its **rate limit or quota** rests for as long as Google asks, and the next key is used.
- If every key is only briefly busy, Margo waits and retries a few times. If every key is invalid, it stops at
  once and says so.
- Keys are stored in **Windows Credential Manager** (`Margo/Gemini/…`). They are never written to
  `settings.json`, logs or the console.

## Privacy

With AI assist on, the text of the paragraphs being checked is sent to Google's Gemini API. Code, equations and
references are never sent. Don't enable AI rules for manuscripts whose contract doesn't allow third-party
processing.
