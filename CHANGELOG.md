# Changelog

All notable changes to Margo are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and Margo uses
[Semantic Versioning](https://semver.org/).

## [Unreleased]

## [1.3.1] - 2026-12-22

### Changed
- **Equation callouts**: the number of a cited equation is always in brackets, also if the number in the equation image has none:
  `Eq. 2.1` → `Eq. (2.1)`. `(Eq. 2.1)` stays, because the callout itself is in brackets. The rule now also covers `Equation 2.1`
  at the start of a sentence, `Eqn`, `eq.`, lists and ranges of any length, numbers such as `5`, `2.1a` and `A.1`, table cells
  and notes, and numbers that are Word cross-references.

### Fixed
- `(Eq. 2.12)` with a number of two or more digits after the point became `(Eq. (2.1)2)`.
- Text added directly beside a Word field, such as a cross-reference, could land inside the field and disappear when Word updated it.
- The help text of buttons such as **Sounds** and **Light / dark** was hidden behind the panel below. It now always appears on
  top and stays inside the window.

## [1.3.0] - 2026-12-22

### Added
- **Ask for a change** (experimental, needs a Gemini key): describe in your own words what should be changed or checked.
  Gemini writes a small search script that Margo tests and runs, or reads the text and suggests edits or gives advice.
  You see every place first and tick the ones you want; they are applied as tracked changes and queries and appear in
  the review list. Only your request is sent to Google. If Gemini has to read the chapter, Margo says how much and asks
  first. **Keep as a rule** saves a script under **My rules**, where it works in every chapter without Gemini.
- **Words derived from scientific names** (ACT 14.5.12): roman and lower case, for example `Feline` → `feline`, `Streptococcal
  infection` → `streptococcal infection`, `Ostracods` → `ostracods`. The capital stays at the start of a sentence, in headings and in
  names. The words are in `lexicons/derived_taxa.tsv`; forms of families named in the chapter are found as well.
- **Unit conversions in tables** (ACT 9.12): a conversion in a column heading, cell or caption, such as `1 cal = 4.184 J`, moves to
  a table footnote with a raised letter at the unit: `ᵃ To convert J to cal, divide by 4.184.` A conversion that is already in
  a table note only gets the missing letter. If the unit isn't found in the table, Margo adds a query.
- **Line breaks in long displayed equations**: an equation that runs over the line now breaks before =, <, >, +, −, × after a
  bracket, not inside brackets or fractions. Equations that fit on one line, in table cells, and chemical reactions are left alone. Word doesn't track these breaks, but
  **Reject** and **Undo** in the review list work for them.
- **Review afterwards**, the new default: Margo applies everything without stopping, then lists every change with its
  page, the rule, and the old and new text. **Go to page** shows it in Word, **Accept** keeps the tracked change, and
  **Reject** puts the original text back or deletes the query. **Accept all** and **Reject all** work on the list
  shown; click a rule's title to see only that rule. **Ask when unsure** and **Ask for every change** still stop
  during the run.
- **Edit** in the review list: write your own wording for a change, or reword a query to the author. Margo updates the
  tracked change or the comment in Word. Rejected items can be edited too, which brings them back.
- Changes of the same rule are stacked in the review list. A stack shows what it changes and how often (for example
  `colour → color ×61`), can be accepted or rejected as a whole, and fans out to look at each change. A button switches
  back to the order of the text.
- **Undo** for every decision in the review list, from the message at the bottom or with <kbd>Ctrl</kbd>+<kbd>Z</kbd>. Rejected
  changes, queries and edits are put back in the Word document too, except
  equations and changes that mix wording with formatting; the card says so.
- **Focus** (<kbd>F</kbd>) reviews one change at a time with the whole sentence: <kbd>→</kbd> accepts, <kbd>←</kbd> rejects,
  <kbd>↓</kbd> leaves it for later. You don't have to wait for Word between decisions.
- A ring shows how many changes and queries are reviewed.
- <kbd>Ctrl</kbd>+<kbd>K</kbd> finds any rule, command or setting.
- Review with the keyboard: arrow keys move between cards, <kbd>A</kbd> accepts, <kbd>R</kbd> rejects, <kbd>E</kbd> edits and
  <kbd>G</kbd> goes to the page.
- Animations and short interaction sounds. Both can be turned off in **Settings**, and the speaker button mutes the
  sounds. Margo also follows Windows' setting for animation effects.
- A sidebar with the rule categories, grouped into Text, Structure and Subjects, with the number of matches after a
  preview. It collapses to icons, and does so by itself in small windows. **Validate a copyedit**, **Settings** and
  the title profile are at the bottom.
- Rule filters: click **Auto**, **Ask** or **Query** to see only those rules. After a preview, **Matches** shows only
  the rules that found something.
- The **changes**, **queries**, **skipped**, **accepted** and **rejected** boxes switch between lists.
- Each rule shows a one-line description in the list; the **i** button still opens the full text.

### Changed
- **Review afterwards** replaces **Don't ask**. In this mode Gemini suggestions are applied too, and marked in the list.
- New look with depth: raised buttons, inset fields, and new colours in light and dark mode (blue for actions, orange for
  attention, plum for queries, green for accepted, red for rejected).
- **Reject all** works by holding the button down, so it can't be clicked by accident.
- The Apply button opens into the progress bar, which shows the percentage.
- Windows no longer goes to sleep in the middle of a run.
- **Preview**, **Apply**, the progress bar and **Stop** are in a bar at the bottom that is always visible.
- The category list is more compact: all categories fit in the default window, and the heading of an open category
  stays in view while its rules scroll.
- Small windows keep the two columns side by side, and the list of results has more room.

### Fixed
- A picture placed in a line of text with a space on both sides was deleted by the rule "No spaces around a slash".
- The list of results kept only the latest 250 entries, fewer than the counters showed.
- Margo could report that Word was not running after Windows had cleaned up temporary files.

## [1.2.3] - 2026-12-22

### Changed
- **Large numbers: numerals with million / billion** (Ask) is now on and runs before the other number rules:
  `2,010,000` → `2.01 million`, `8,000,000,000` → `8 billion`, `2,000,000-3,000,000` → `2–3 million`. Spelled-out
  large numbers become numerals too, also at the start of a sentence: `Eight billion people` → `8 billion people`,
  `twenty-five million` → `25 million`, `two and a half billion` → `2.5 billion`. Exact counts that would need
  more than two decimals (`2 345 678`), ID and patent numbers, and phrases such as `a million` are left alone.
- **Number starting a sentence** and **Spell out one through nine** leave a number with million or billion as
  a numeral (`8 billion people`).

## [1.2.2] - 2026-12-22

### Changed
- **Percent: % symbol, closed up** now also writes the word after a number as the symbol: `64 percent` → `64%`,
  `75 per cent` → `75%`, `a 10-percent rise` → `a 10% rise`. Words without a number, such as `ten percent` or
  `the percent removal`, are left alone. With **Ranges: unit once**, `64 percent-100 percent` and `64%-100%`
  become `64–100%`.

## [1.2.1] - 2026-12-21

### Changed
- Table headings in sentence case keep the capital of the first word inside parentheses:
  `Spray Drying (Conventional Method)` → `Spray drying (Conventional method)`. Table text is unchanged.

## [1.2.0] - 2026-12-21

### Added
- Abbreviations are written in full only once: **Abbreviations: full form once, then the abbreviation** (Ask). The
  first mention gets the full form with the abbreviation, for example `chemical oxygen demand (COD)`, and later
  full forms or repeated definitions become `COD`. Plurals (`MMOs`) and hyphenated full forms are handled. The
  abstract and the main text count separately; headings, captions, tables, acknowledgments and references are left
  alone. In the validation report these appear under Other rules › Abbreviation.

  A full form written before the first abbreviation gets the abbreviation added, and "chemical oxygen demand COD"
  (no parentheses) becomes `chemical oxygen demand (COD)` at first use and `COD` after that.
- Endnotes used as references (style sheet): **Endnote references → [n] citations** replaces each endnote mark
  with its number in square brackets before the full stop, joining nearby superscript reference numbers
  (`methods.3,¹⁶,¹⁷` → `methods [3,6,7].`), and **References list from the endnotes** adds them as a numbered
  list (Ref title and Refs styles) at the end of the chapter. Endnotes that are ordinary notes are left alone.
- **Unit symbol mol after a number** (`4 moles` → `4 mol`), **No spaces around a slash**
  (`steel / glass` → `steel/glass`) and **Run-in list items in lower case** (`and (iii) Drying` →
  `and (iii) drying`).

### Changed
- Validation statuses are now **Fixed**, **Missed**, **Wrong Change** and **Query Pending** (were Correct, Missed,
  Wrong and Review), in the app and in the Excel report. Each status has its own colour, the Summary tab explains
  each one, and the Status cells in the report offer the four statuses as a drop-down list.
- On by default now, after checking them on chapters 2 and 12: **Range with the unit given once**
  (`64%-100%` → `64–100%`, `20 °C-45 °C` → `20–45 °C`; an em dash between the values is accepted too, and a range
  starting below zero is left alone), **No period after the heading number** (`12.1. Introduction` →
  `12.1 Introduction`), and table headings and table text in sentence case.
- Table text in sentence case also lowercases words the chapter uses nowhere else (`Resistance to Corrosion` →
  `Resistance to corrosion`) unless they are names, and the second part of a hyphenated word
  (`Plant-Based` → `Plant-based`). A capital after an arrow is kept.

### Fixed
- An abbreviation used one mention before its definition is no longer accepted as defined.
- A hyphen set in superscript is changed to a minus sign: `8e-` → `8e−`.
- Superscript citations after a full stop or comma go before it: `production.⁹` → `production [9].` (was
  `production. [9]`). Runs of numbers are shortened: `[10,20–23]`.
- Prefixes in title-case headings are closed up: `(Non-Thermal)` → `(Nonthermal)`, not `(Non-thermal)`.
- US spelling: `favouring` → `favoring`, and `by-product` → `byproduct` (Merriam-Webster).

## [1.1.0] - 2026-12-18

### Added
- **Validation report.** **Validate** checks a finished copyedit against the style rules and exports an Excel
  workbook: one tab per rule area with Before, After and a picture of the tracked change, plus a summary and a list
  of all findings. Each finding is Correct, Missed, Wrong or Review, and can be changed before exporting. Validating
  never changes the document.
- 32 style-sheet checks (IDs starting with `SS-`), for example operator spacing, bold volume numbers in references,
  ORCID format and table heading case. They're used for validation and are off by default when applying rules.

### Fixed
- Citation format no longer moves the period of "et al." (`Baker et al. [7] reported` became
  `Baker et al [7]. reported`). **Chapters processed with 1.0.5 or earlier should be checked for this.**
- Spelling out numbers leaves dates (`2 October 2007`) and abbreviated hours (`5 h`) alone.
- A number such as `12 000 ppm` at the start of a sentence is queried instead of partly spelled out.
- Units keep their lowercase at the start of table cells and headings (`mmol h−1`).
- Postal codes with a hyphen are removed completely from affiliations.
- Bold callouts written as `Fig. 2.4`, or with only one part in bold, are set in roman.

## [1.0.5] - 2026-12-16

### Changed
- Number conversion (2.15 spell out one through nine, 2.14 numbers at the start of a sentence) now depends on
  context:
  - Chemical formulas and reactions keep their numerals: `H₂O`, `CO₂`, `2H₂ + O₂ → 2H₂O`, `2 H2O molecules`,
    `3 NaCl`, and any number in a sentence that contains a reaction arrow.
  - Measurements keep numerals, including units written as words: `5 grams`, `3 hours`, `5 volts`, `4 percent`,
    `5 wt%`, `3-fold`.
  - Values keep numerals: pH values, `less than 2`, `ratio of 3`, `n = 2`.
  - Ordinary counts are spelled out (`2 types` → `two types`), with a capital at the start of a sentence.
  - A sentence that starts with a measurement or a formula keeps the numeral and gets a query asking the author
    to reword it.

### Fixed
- `Fig. 2.6 shows…` is no longer treated as a sentence that starts with a number.

## [1.0.4] - 2026-12-15

### Fixed
- Unmatched brackets (14.2.8) no longer queries part labels such as `(a)`, `(b)`, `(c)` and `(i)`. Only brackets
  that are really unclosed are queried.

## [1.0.3] - 2026-12-15

### Added
- **Skip**, its <kbd>S</kbd> shortcut and **Skip the rest of this rule** now ask for confirmation, showing what
  will be left out. <kbd>Enter</kbd> or <kbd>S</kbd> confirms; <kbd>Esc</kbd> or **Go back** returns to the
  change.

## [1.0.2] - 2026-12-15

Changes from a reviewer's feedback on a sample chapter.

### Added
- Rule 14.4-eqsp: spacing in chemical reactions (`Li+(aq)+e− ⇌ Li(s)` → `Li+(aq) + e− ⇌ Li(s)`,
  `H2 O(l)` → `H2O(l)`).
- Rule 14.1-EQ: styling inside Word equations. Single-letter variables and lowercase Greek are italic; words,
  labels and formulas (`rate`, `J_a`, `M_MnO2`, `Fe³⁺`) are roman; uppercase Greek is roman; `I.d` becomes
  `I·d`. Word doesn't track formatting inside equations, so each fix is a tracked replacement of that part.
- Rule 14.4-EQBAL: a query when a product element is missing on the left of a reaction (`Mnⁿ⁺ + ne⁻ → M`).
- "Name et al. [n]" is checked against the authors of reference n: `Robinson [42]` for one author,
  `Paunovic and Schlesinger [31]` for two, and `Wang and et al.` becomes `Wang and Zhou`.
- Optional AI rule AI-PARALLEL rewrites faulty parallel structure.
- Word's author and cut-and-paste settings are saved before a run and restored the next time Margo starts if
  a run was interrupted.

### Changed
- The default author for tracked changes and queries is now `CE`.
- Inclusive language (0.7) makes the change (`master` → `primary`, `whitelist` → `allowlist`) and adds a query
  asking the author to confirm it. Technical terms such as "master equation" are kept.
- Fewer unnecessary queries: none for abbreviations in Acknowledgments or Funding, and Gemini no longer asks for
  references, expansions or confirmation of routine edits. Clear misspellings are corrected directly.
- During a run, Margo shows the final text with simple markup, so deleted text is never edited, and then
  restores your view. Edits that make another rule apply are followed up, and a re-run doesn't add the same
  query twice.

### Fixed
- Hyperlinks, fields, equations and locked content controls are never edited.
- Edits no longer fail while Word is busy (legacy `.doc`, autosave): Margo waits and retries.
- A document protected against editing gets a clear message instead of a run full of errors.
- Spell-out no longer turns a subscript digit in a formula (`M_MnO2`) into a word.
- With only invalid Gemini keys, Margo stops at once and says the key was rejected.
- References written as `Liu, A., Zhang, B., …` are read with all their authors, and journal abbreviations
  (`J. Chem.`) are no longer taken for author names.

## [1.0.1] - 2026-12-14

### Added
- AI assist with Google Gemini:
  - review-only AI rules;
  - any number of fallback API keys, with automatic switching on errors and rate limits;
  - a key test;
  - a free-text model name (default `gemini-3.5-flash-lite`).
- `Margo.exe --selftest` writes `margo_selftest.txt`, with a connectivity and key check (keys masked).
- Console tab with Copy and Clear.
- Theme and open rule groups are remembered between launches.

### Fixed
- Word's "smart cut and paste" could add or remove spaces around deleted text. It's now turned off during a
  run and restored afterwards.
- `non-Newtonian` was closed up; references with several initials and semicolons were mangled; the German
  decimal comma touched figure and table numbers.
- Gemini answers that were blocked, cut off or not valid JSON stopped the run. They're now isolated and
  skipped, overloaded models are retried, and an offline PC gets a clear message.
- Tracked changes show the author set in Margo even when Word is signed in to an Office account.

## [1.0.0] - 2026-12-14

### Added
- First release: a pywebview app that applies ACT Guidelines CE v6.9.1 rules to the open Word document as
  tracked changes and `AU:` queries, with Auto, Ask and Query modes, title profiles, CSV run logs and a
  standalone `Margo.exe`.

[1.3.1]: #131---2026-12-22
[1.3.0]: #130---2026-12-22
[1.2.3]: #123---2026-12-22
[1.2.2]: #122---2026-12-22
[1.2.1]: #121---2026-12-21
[1.2.0]: #120---2026-12-21
[1.1.0]: #110---2026-12-18
[1.0.5]: #105---2026-12-16
[1.0.4]: #104---2026-12-15
[1.0.3]: #103---2026-12-15
[1.0.2]: #102---2026-12-15
[1.0.1]: #101---2026-12-14
[1.0.0]: #100---2026-12-14
