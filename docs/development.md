# Development

## Project layout

```
act_tool/
├── act_gui.py          # pywebview launcher and the JS API (also --demo, --selftest)
├── runner.py           # worker thread: runs rules, pauses for review, writes logs
├── word_bridge.py      # Word COM access: visible text, tracked edits, comments, equations, view and options
├── engine.py           # rule catalogue loader, title profiles, lexicons, scan pipeline
├── core.py             # Hit / Para / Snapshot / Ctx data model and paragraph role detection
├── ai.py               # Gemini client: key fallback, retries, JSON answers
├── docx_snapshot.py    # reads a .docx without Word (used by simulate.py and tests)
├── revisions.py        # text before and after the tracked changes of chosen authors
├── validate.py         # validation: Correct / Missed / Wrong / Review findings
├── report_xlsx.py      # writes the findings to Excel, with tracked-change pictures
├── simulate.py         # accuracy check against a copyedited reference file
├── rules/
│   ├── act_rules.yaml  # the rule catalogue: id, ACT number, title, guideline text, mode, scope, handler
│   ├── report_rules.yaml  # tabs and rows of the validation report, and the rules behind each row
│   └── *.py            # rule handlers by area (text, numbers, hyphens, structure, chemistry, equations, …)
├── profiles/           # title profiles (style sheets as YAML)
├── lexicons/           # word lists: US/UK, journal abbreviations, eponyms, units, inclusive terms, …
├── ui/                 # index.html, app.js, style.css
├── packaging/          # icon and Windows version resource
└── tests/
```

All Word access runs on one dedicated COM thread. The UI polls the runner every 250 ms; pauses are a blocking
wait on that thread.

## Setup

```bat
cd act_tool
python -m pip install -r requirements.txt
python act_gui.py --demo     :: UI without Word
python act_gui.py            :: attach to the document open in Word
```

## Adding a rule

1. **Catalogue entry** in `rules/act_rules.yaml`:

   ```yaml
   - id: "2.17-range"
     group: "2 Numbers & units"
     act: "2.17"
     title: "Number ranges with closed en rule"
     text: "Number range: 1–3 (en rule, closed up). Reference page ranges with en rule."
     mode: AUTO            # AUTO | CONFIRM | FLAG
     lang: en              # en | de | any
     handler: ranges_en_dash
     # optional: roles, subject: [chemistry], default: false, ai: true
   ```

2. **Handler** in the matching `rules/*.py` module:

   ```python
   @handler("ranges_en_dash")
   def ranges_en_dash(ctx, rule):
       hits = []
       for p, m in finditer(ctx, rule, RANGE_RX, roles=ALL_NUM_ROLES):
           hits.append(mk(rule, p, m.start(), m.end(), new_text, note="number range: en rule"))
       return hits
   ```

   A handler returns `Hit`s: a replacement (`new`), a formatting change (`fmt`), an author query (`query`), or an
   equation change (`eq`). Offsets refer to the paragraph's visible text. Locked spans (fields, equations,
   hyperlinks) are filtered out by the engine.

3. **Tests:** add the guideline's examples to `tests/test_rules.py` or a dedicated test file.

## Tests

| Command | Needs Word | What it checks |
|---|---|---|
| `python -m pytest tests -q` | No | Rules on the ACT examples, validation report, Gemini client against a fake server, UI in headless Edge |
| `python tests/live_test.py` | Yes | End-to-end run on sample documents |
| `python tests/variety_test.py [variant…]` | Yes | 18 document variants (fields, tables, notes, tracked changes by others, legacy `.doc`, RTF, protected, 1,500 paragraphs, …), checking that rejecting Margo's changes restores the original text and that a second run changes nothing |
| `python tests/eq_live_test.py` | Yes | Equation styling and reaction checks inside Word equations |
| `python tests/review_live_test.py [edits\|wording\|run\|ask]`, `eqbreak_live_test.py`, `table_live_test.py` | Yes | Review list (reject, edit, undo), Ask for a change; line breaks in equations; unit conversions in tables |
| `python tests/ai_live_test.py` | Yes | AI pauses in Word, with a fake Gemini server |

Live tests create their own documents in `../test_runs/` and never touch documents you have open.

## Accuracy check

Run all rules on a source chapter offline, as if every change were accepted, and compare the result with the
copyedited version paragraph by paragraph:

```bat
python simulate.py <source.docx> <copyedited.docx> [profile.yaml] --diffs
python simulate.py <source.docx> <copyedited.docx> --rule 2.15-spell
```

It reports recall (how many of the copyeditor's edits Margo reproduces), precision (how many of Margo's edits the
copyeditor also made), and the queries raised per rule.

## Building the standalone exe

```bat
build_exe.bat
```

This produces `dist\Margo.exe`: one file containing Python, the rules, lexicons and UI. Before building, make
sure `Margo.exe` isn't running. Afterwards, check the build with:

```bat
dist\Margo.exe --selftest
```

## Releasing

1. Update the version in `version.py`, `packaging/version_info.txt`, the `?v=` links in `ui/index.html`, the
   headers of `ui/app.js` and `ui/style.css`, and `run.bat`.
2. Add the release to [CHANGELOG.md](../CHANGELOG.md) and update the version badge in the README.
3. Run the tests, build the exe, run the self-test, and zip `Margo.exe` as `Margo vX.Y.Z.zip`.
