<div align="center">

<img src="act_tool/packaging/margo.png" alt="Margo logo" width="96">

# Margo

**A copyediting assistant for Microsoft Word that applies the Wiley ACT Guidelines (CE v6.9.1) to the chapter you have open, as tracked changes and author queries you review.**

![Version](https://img.shields.io/badge/version-1.3.0-1f3a8a)
![Platform](https://img.shields.io/badge/platform-Windows%2010%20%7C%2011-0078d4)
![Microsoft Word](https://img.shields.io/badge/Microsoft%20Word-desktop-2b579a)
![Python](https://img.shields.io/badge/python-3.12-3776ab)
![Tests](https://img.shields.io/badge/tests-318%20passing-2e7d32)
![License](https://img.shields.io/badge/license-proprietary-b91c1c)

<img src="docs/images/margo-review.png" alt="Margo after a run: every change listed for review, with the rule list on the left" width="860">

</div>

---

## Contents

- [Why Margo](#why-margo)
- [Features](#features)
- [How it works](#how-it-works)
- [Requirements](#requirements)
- [Installation](#installation)
- [Quick start](#quick-start)
- [Rule coverage](#rule-coverage)
- [Accuracy](#accuracy)
- [Privacy and data handling](#privacy-and-data-handling)
- [Documentation](#documentation)
- [Development](#development)
- [Changelog](#changelog)
- [License](#license)

## Why Margo

Much of copyediting is mechanical: spelling variants, en dashes in ranges, thin spaces before units, reference
punctuation, figure callouts, chemical formula formatting. Margo does that part inside Word, where the
copyeditor already works, and leaves every judgement call to a person:

- **Nothing is hidden.** Every edit is a Word tracked change and every query is a Word comment, so the
  normal Accept/Reject workflow still applies.
- **You stay in control.** Margo works through the whole chapter without stopping, then lists every change with its
  page, so you can go to it in Word and accept, edit or reject it.
- **It follows the title's style sheet.** US or UK spelling, number style, reference format and the word list
  come from a per-title profile.

## Features

- **150+ rules** for spelling, punctuation, numbers and SI units, hyphens and dashes, headings, figures and
  tables, lists, maths, chemistry, life sciences, references and citations. German-language titles have their
  own rule set.
- **Three modes per rule:**
  - **Auto** fixes are applied directly.
  - **Ask** fixes can be wrong, so they are marked *Check* in the review list. Margo can also stop at each one.
  - **Query** inserts an editable `AU:` comment for the author.
- **Equation-aware.** Text rules never touch Word equations, fields, hyperlinks or locked content. Equation rules
  check italic versus roman styling and whether reactions balance.
- **Context-aware numbers.** `2 types` becomes `two types`, while `5 grams`, `pH 3`, `H₂O` and `2H₂ + O₂ → 2H₂O`
  keep their numerals.
- **Reference checks.** Author lists, `et al.` usage against the reference list, journal abbreviations, DOIs,
  duplicates, and citations without a matching entry.
- **Validation report.** Checks a finished copyedit against the style rules and exports an Excel workbook with
  Before, After and tracked-change pictures, sorted by rule area. You review the findings before exporting.
- **Optional AI assist** with Google Gemini for checks that need judgement: proper nouns after colons, titles
  to italicize, grammar, inclusive language, parallel structure. AI suggestions are
  marked in the review list, and the "Ask" settings show you each one before it is applied.
- **Ask for a change (experimental).** Say in your own words what should be changed or checked. Gemini writes a small
  script that Margo runs, or suggests edits after you agree to send the text. You tick what you want, and can keep a
  script as your own rule. See [AI assist](docs/ai-assist.md#ask-for-a-change-experimental).
- **Safe by design:**
  - each rule is one Word Undo step;
  - a CSV log is written for every run;
  - Word's settings are restored after a run, even if the run was interrupted;
  - documents protected against editing are detected before anything is changed.

## How it works

```
┌──────────────┐  pywin32 / COM   ┌───────────────────────────┐
│ Margo window │ ───────────────► │ Microsoft Word (open doc) │
│  (pywebview) │ ◄─────────────── │  tracked changes + AU:    │
└──────┬───────┘   select, undo   │  comments                 │
       │                          └───────────────────────────┘
       ▼
 rules engine ── title profile (US/UK, numbers, refs, word list)
       │
       └─ optional: Gemini API (review-only suggestions)
```

1. Margo attaches to the document open in Word and reads the final text, ignoring tracked deletions.
2. Each selected rule finds its matches in Python.
3. Changes are written back to Word one at a time, as tracked changes in your name. Margo keeps track of where each one
   is, so you can go to it or reject it afterwards.

## Requirements

| | |
|---|---|
| Operating system | Windows 10 or 11 |
| Word | Microsoft Word for Windows (desktop) |
| Runtime | Microsoft Edge WebView2 (included in Windows 11) |
| From source only | Python 3.12, plus the packages in [`act_tool/requirements.txt`](act_tool/requirements.txt) |
| AI assist (optional) | A Google Gemini API key ([get one](https://aistudio.google.com/apikey)) |

## Installation

**Standalone app (recommended):** download `Margo.exe`, or build it yourself (see [Development](#development)),
and run it. Python isn't needed. On first start, Margo creates `settings.json`, `logs\` and `profiles\` next to
the exe, or in `%LOCALAPPDATA%\Margo` if that folder is read-only.

**From source:**

```bat
git clone <repository-url>
cd ccoopyeediitiing\act_tool
python -m pip install -r requirements.txt
python act_gui.py
```

To try the interface without Word, run `python act_gui.py --demo`.

## Quick start

1. **Open the chapter** (`.docx`) in Word.
2. **Start Margo.** It shows the open document at the top. If several documents are open, pick one.
3. In ⚙ **Settings**, choose the **title profile** and the **author name** for tracked changes (default `CE`).
4. **Choose what to fix.** The recommended rules are preselected. **Preview** counts the matches per rule without
   changing anything; **Matches** then lists only the rules that found something. Click **Auto**, **Ask** or
   **Query** above the list to see only those rules, or pick a category in the sidebar.
5. Click **Apply**. When the run is finished, review the list of changes. **Go to page** shows the change in Word,
   **Accept** keeps it as a tracked change, **Edit** lets you use your own wording (also for queries), and **Reject**
   puts the original text back or deletes the query. Click
   the boxes above the list to switch between changes, queries, skipped, accepted and rejected.

   To decide during the run instead, choose **Ask when unsure** or **Ask for every change**. Margo then stops with the
   text selected in Word:

   | Key | Action |
   |---|---|
   | <kbd>Enter</kbd> | Accept |
   | <kbd>S</kbd> | Skip (asks to confirm) |
   | <kbd>E</kbd> | Edit the replacement |
   | <kbd>A</kbd> | Accept all of this rule |

6. Review the result in Word as usual: **Review › Accept/Reject**.

To check a chapter that has already been copyedited, open it and click **Validate a copyedit** in the sidebar. Margo
compares the text before and after, you confirm the findings, and it saves an Excel report:

<img src="docs/images/margo-validate.png" alt="Validation findings sorted by status, with the tracked change and the rule shown for each" width="860">

See the [user guide](docs/user-guide.md) for review modes, options, validation, logs and the console.

## Rule coverage

| Group | Rules | Examples |
|---|---:|---|
| 0 General & spelling | 6 | US/UK spelling, style-sheet word list, inclusive language, repeated words |
| 1 Punctuation & word styles | 20 | Curly quotes, lowercase after colon, Latin abbreviations, abbreviations defined once |
| 2 Numbers & units | 23 | Ranges with en dash, `64%-100%` → `64–100%`, thin space before units, `80◦C` → `80 °C`, dates |
| 3 Hyphens & dashes | 6 | `non-linear` → `nonlinear`, `Michaelis–Menten`, en dash for linked items |
| 7 Headings | 4 | Title case without end period, lone subsections, section order |
| 8–9 Figures & tables | 16 | `Fig. 2.1` → `Figure 2.1`, part labels, captions, figures cited in order, table headings, unit conversions in footnotes |
| 11 Lists | 3 | Inline markers `1) 2)` → `(i) (ii)`, list punctuation, run-in items in lower case |
| 14.1 Maths & equations | 10 | Line breaks in long equations, italic variables, roman words and labels, `I.d` → `I·d`, equation callouts |
| 14.4 Chemistry | 18 | Subscripts and charges, hydrates `·`, state symbols, reaction spacing and balance |
| 14.5 Life sciences | 5 | Italic genus and species, `Streptococcal` → `streptococcal`, protected terms |
| 15 References & citations | 26 | Author lists, endnotes → `[n]` and a References list, journal abbreviations, DOIs |
| Opener (style sheet) | 10 | Author line, affiliation markers and addresses, corresponding author, keywords |
| German titles | 13 | „Anführungszeichen“, `z. B.`, decimal comma, `Abb.`/`Tab.` |
| AI assist (Gemini) | 7 | Optional, always reviewed |

The full catalogue, with the ACT guideline text for each rule, is in
[`act_tool/rules/act_rules.yaml`](act_tool/rules/act_rules.yaml) and in the ⓘ panel for each rule in the app.

## Accuracy

Margo is measured against a chapter copyedited by a professional copyeditor, comparing the tool's output with
the copyeditor's, edit by edit:

| Metric | Result |
|---|---:|
| Copyeditor's edits reproduced (recall) | **81.7 %** |
| Margo's edits that the copyeditor also made (precision) | **90.5 %** |

Most of what remains is rewording and judgement calls, which are deliberately left to the copyeditor.

The validation report was tested on the same chapter. With every confirmed edit undone, it reported 98 % of them as
missed or for review; when the edits were damaged, none of the resulting errors was called correct. One chapter is
limited evidence, so expect these figures to change with other titles.

## Privacy and data handling

- **Without AI assist, nothing leaves your PC.** Margo talks only to Word.
- **With AI assist,** the text of the paragraphs being checked is sent to Google's Gemini API. Code, equations
  and references are never sent. Preview and Apply share one request per batch.
- **With Ask for a change,** only your request is sent. If Gemini has to read the text, Margo shows how many paragraphs
  would go to Google and waits for your OK.
- **API keys** are stored in Windows Credential Manager, never in `settings.json`, logs or the console.
- **Run logs** (`logs\*.csv`) and **validation reports** contain excerpts of the edited text. Treat them like the
  manuscript.

## Documentation

| Guide | What it covers |
|---|---|
| [User guide](docs/user-guide.md) | Modes, review panel, options, validation report, profiles, logs, console, troubleshooting |
| [AI assist](docs/ai-assist.md) | Gemini setup, keys and fallback, the AI rules, Ask for a change, privacy |
| [Development](docs/development.md) | Project layout, adding a rule, tests, accuracy check, building the exe |

## Development

```bat
cd act_tool
python -m pytest tests -q          :: 318 tests, no Word needed
build_exe.bat                      :: builds dist\Margo.exe
```

See [docs/development.md](docs/development.md) for the architecture, live Word tests and how to add a rule.

## Changelog

Release notes are in [CHANGELOG.md](CHANGELOG.md).

## License

Copyright © 2026 djoe-hbs. All rights reserved.

Margo is proprietary software. Use, copying, modification and distribution require the copyright holder's
written permission; see [LICENSE](LICENSE). Third-party components and their licenses are listed in
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
