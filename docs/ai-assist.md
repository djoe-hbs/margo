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

- **Always marked.** With **Review afterwards**, suggestions are applied as tracked changes and marked Gemini in the
  review list. With the two **Ask** settings, every suggestion pauses for Accept, Skip or Edit.
- **Checked before you see them.** A suggestion is dropped (and noted in the Console) if:
  - its quoted text isn't found in the paragraph;
  - it changes more than the rule allows;
  - it is a query the copyeditor doesn't want, such as asking for references or expansions.
- **Batched.** The selected AI checks share one request per ~7,000 characters, and answers are reused, so
  **Preview** followed by **Apply** calls Gemini once.
- **Resilient.** If an answer is blocked, cut off or malformed, the batch is split to isolate the problem
  paragraph. That paragraph is skipped and the rest of the run carries on.

## Ask for a change (experimental)

For something the rules don't cover, click **Ask for a change** in the sidebar (or find it with Ctrl+K) and write what
you want in your own words, for example *Change "client" to "customer", but not inside quotation marks*.

Gemini decides how to do it:

| Way | When | What is sent to Google |
|---|---|---|
| **Script** | The change can be found by searching: terms, spelling, punctuation, numbers, capitals, italics | Only your request |
| **Suggested edits** | The sentences must be understood: tone, clarity, active voice | Your request, and the text after you click **Send the text** |
| **Advice** | You asked for a check or a recommendation | The same as for suggested edits |
| **Answer** | A general question, or something Margo can't do | Only your request |

- **You decide.** You get a list of all places before anything changes. Untick what you don't want, then click
  **Apply**. The changes are tracked and appear in the review list, where you can still edit, reject or undo them.
- **Doubtful suggestions start unticked:** those that change a number or touch italic, superscript or subscript text.
  Advice is unticked too; tick a note to add it as an author query.
- **What a script is.** It is a list of search patterns with an action: replace, delete, change capitals, change the
  format or add a query. It is not program code, and it can't open files or go online. Gemini also writes examples, and
  Margo tests the script on them before it is used. If the test fails, Gemini has to correct it. Open **The script** in the
  list to read it.
- **Limits.** You can name one section ("in section 2.3") or a kind of text ("in headings"). Links, code, equations and
  Word fields are left alone. Ask can't add or move paragraphs, or change styles, tables and pictures.
- **Keep as a rule** saves a script on your PC under **My rules** in the rule list, switched off. Switched on, it runs with
  the other rules in every chapter, without Gemini. Delete it in the Ask window.
- A request takes from a few seconds to half a minute. Free Gemini keys allow only a few requests per minute; if the
  limit is reached, wait a minute.

Gemini can misunderstand a request or miss places, so read the list before you apply it.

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
references are never sent. **Ask for a change** sends only your request, and the text only after you agree; references
are included only if your request is about them. Don't enable AI rules for manuscripts whose contract doesn't allow third-party
processing.
