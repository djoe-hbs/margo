# User guide

This guide covers using Margo day to day. For setup, see the [README](../README.md#installation).

- [The window](#the-window)
- [Rule modes](#rule-modes)
- [Review options](#review-options)
- [Reviewing a change](#reviewing-a-change)
- [Validation report](#validation-report)
- [Title profiles](#title-profiles)
- [Undo, logs and the console](#undo-logs-and-the-console)
- [What Margo leaves alone](#what-margo-leaves-alone)
- [Troubleshooting](#troubleshooting)

## The window

| Area | Purpose |
|---|---|
| Header | The Word document Margo is working on (pick one if several are open), refresh, theme, ⚙ Settings |
| **1 Choose what to fix** | The rule catalogue by ACT section. **Recommended** selects the default set. Rules that don't apply to the title profile (for example German rules on an English title) are greyed out. The ⓘ button shows the ACT guideline text. |
| **2 Apply to the document** | Review mode, the queries switch, **Preview**, **Apply** and **Validate** |
| **3 What happened** | Counters and a live list of changes. The **Console** tab shows technical activity. |

**Preview** reads the document and counts the matches for each rule without changing anything. Use it to see
which rules matter for a chapter before applying them.

## Rule modes

| Badge | Mode | Behaviour |
|---|---|---|
| **Auto** | Fixed for you | Applied straight away as a tracked change |
| **Ask** | You confirm | Pauses with the text selected in Word: Accept, Edit or Skip |
| **Query** | Note to the author | Pauses with a ready-made `AU:` query you can edit, inserted as a Word comment. Some query rules also make a change, such as inclusive language and "et al." fixes. |

## Review options

| Option | Effect |
|---|---|
| **Ask when unsure** (default) | Auto rules apply directly; Ask and Query rules pause |
| **Ask for every change** | Every change pauses, including Auto rules |
| **Don't ask** | Ask rules and queries go straight through. AI suggestions still pause. |
| **Add author queries as Word comments** | Off leaves query rules out of the run |

## Reviewing a change

The review panel shows the context, the change (`old → new`), the rule's note and an optional query box.

| Key | Button | Action |
|---|---|---|
| <kbd>Enter</kbd> | Accept / Add query | Apply the change or insert the query |
| <kbd>S</kbd> | Skip | Leave this one out. Asks for confirmation; <kbd>Enter</kbd> confirms, <kbd>Esc</kbd> goes back. |
| <kbd>E</kbd> | Edit | Type your own replacement |
| <kbd>A</kbd> | ⋯ › Accept all of this rule | Apply the rest of this rule without pausing |
| | ⋯ › Skip the rest of this rule | Move on to the next rule (asks for confirmation) |
| | ⋯ › Stop the run | Stop. Changes made so far stay as tracked changes. |

Text typed in the query box while accepting a change is added as an `AU:` comment on that change.

## Validation report

**Validate a finished copyedit and export an Excel report** checks a chapter that has already been copyedited. It
only reads; the document isn't changed.

1. Open the copyedited chapter in Word and choose the title profile in ⚙ **Settings**.
2. Click **Validate…** and tick whose tracked changes are the copyedit. Changes by anyone else count as part of the
   original text. If the changes were already accepted, choose the original file instead.
3. Go through the findings. Those still pending come first.

   | Status | Meaning |
   |---|---|
   | **Fixed** | Fixed correctly: the edit gives the result the rule asks for, or the needed query was raised |
   | **Missed** | Not fixed: the error is still in the edited text; After shows the correction |
   | **Wrong Change** | Changed, but wrongly: the edited place still breaks the rule, or the edit introduced the error |
   | **Query Pending** | Waiting for a decision: an author query that may be needed, an edit no style rule covers, or a case Margo isn't sure about |

   <kbd>1</kbd> Fixed · <kbd>2</kbd> Missed · <kbd>3</kbd> Wrong Change · <kbd>X</kbd> leave out · <kbd>↑</kbd>
   <kbd>↓</kbd> move. **Show in Word** selects the paragraph.
4. **Export Excel report** and choose a folder. An existing report is never overwritten. Findings you didn't decide
   are exported as Query Pending. Each status has its own colour in the report, and the Status
   cells have a drop-down list, so the team can change a status in Excel without mistyping it.

![Validation findings before export](images/margo-validate.png)

Not checked: styling inside Word equations, and serial commas still missing between ordinary words. Rules that need
a person are listed on the Summary tab.

## Title profiles

A profile captures one title's style sheet. Profiles are YAML files in `profiles\`, next to `Margo.exe`, or in
`act_tool/profiles/` when running from source:

- language (English or German) and spelling (US or UK);
- subject areas (for example chemistry or maths), which switch on the matching rule groups, and whether the book
  is printed in black and white;
- number style (for example, spell out below 10) and units;
- reference style: separator, `and` before the last author, DOI form, journal abbreviations;
- the title's word list and fixed replacements;
- how the manuscript's Word style names map to roles (heading, caption, reference…).

To set up a new title, copy the closest profile, edit it and choose it in ⚙ **Settings**.

## Undo, logs and the console

- **Undo:** each rule is one Word Undo step, labelled `ACT <rule>`. Ctrl+Z in Word undoes a whole rule.
- **Logs:** every run writes `logs\<document>_<date>.csv` with each change, skip and query. **Open log files**
  opens the folder. Logs contain short excerpts of the text, so keep them with the manuscript.
- **Console:** a live view of Word, rule and Gemini activity. **Copy** puts it on the clipboard; **Clear**
  empties it. A red badge counts new warnings.
- **Self-test:** `Margo.exe --selftest` writes `margo_selftest.txt` with version, connectivity and key checks.
  Keys are masked.

## What Margo leaves alone

- Text inside Word **equations**, **fields** (citations, cross-references, dates, tables of contents),
  **hyperlinks** and **locked content controls**. Only the equation rules work inside equations.
- **Tracked deletions.** Margo works on the final text.
- **Code** (paragraphs in code or monospace styles).
- Rewording, factual checks, artwork and table content stay with the copyeditor.

## Troubleshooting

| Symptom | What to do |
|---|---|
| "is protected (read-only)" | Turn off the protection in Word: **Review › Restrict Editing › Stop Protection** |
| Changes show the wrong author name | Set the author in ⚙ Settings. Margo sets Word's name during a run and restores it afterwards. |
| No document listed | Open the document in Word first, then click refresh ⟳ |
| A run was interrupted (Margo closed or crashed) | Start Margo again: it restores Word's author and cut-and-paste settings automatically |
| AI rules report "key not valid" | Check or replace the key in ⚙ Settings › AI assist, then click **Test keys** |
