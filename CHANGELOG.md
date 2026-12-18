# Changelog

All notable changes to Margo are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and Margo uses
[Semantic Versioning](https://semver.org/).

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

[1.1.0]: #110---2026-12-18
[1.0.5]: #105---2026-12-16
[1.0.4]: #104---2026-12-15
[1.0.3]: #103---2026-12-15
[1.0.2]: #102---2026-12-15
[1.0.1]: #101---2026-12-14
[1.0.0]: #100---2026-12-14
