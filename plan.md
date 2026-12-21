# Plan: Automate the ACT Guidelines CE v6.9.1 editing rules

## Context

The goal is to automate the **editing rules in `Advanced Content & Trade Content (ACT) Guidelines CE v.6.9.1.pdf`** inside Word itself. The copyeditor opens the chapter in Word as usual, and a **Python desktop GUI (pywebview: HTML/CSS/JS window, Python backend exposed through `js_api`)** runs next to it. Clicking a rule (or rule group) in the GUI applies that rule **to the currently open Word document** through Word COM automation (pywin32), with Track Changes on. Rules marked AUTO are applied directly. When a rule needs **human validation**, the tool **pauses**: it selects the hit in Word, scrolls it into view, and asks the user in the GUI (Accept / Skip / Edit / Add query / Apply all remaining). Rules marked FLAG insert an AU: comment after the user confirms the wording. Title-specific choices that ACT leaves open (US vs UK, number style, reference style) come from the title stylesheet. The Chapter 2 input/output pair (`input/.../c02.docx` → `output/c02.docx`, edited by a professional copyeditor) is the test case that shows the rules have been applied correctly.

The ACT PDF is an excerpt of about 90 rules. About a third are **German-language only** (suffix "a" plus "German language"). Those apply only when the title language is German, and they are just as automatable.

Legend: **AUTO** = deterministic fix as a tracked change, no pause. **AUTO+FLAG / AUTO/FLAG** = fix when certain, otherwise **CONFIRM** (pause: the user accepts or skips each hit). **FLAG** = pause, then insert a user-approved AU: query; no text change · **MANUAL** = no reliable automation · **N/A-ME** = ACT says "Addressed in Mechanical Editing" (already handled by Wiley's ME tool; skip)

---

## Rule-by-rule automation map

### 0. General
| Rule | What | Mode | How |
|---|---|---|---|
| 0.2d | German titles follow Duden | FLAG | Language switch: load the German rule pack + de dictionary |
| 0.4 | Spelling: Merriam-Webster (Wiley Standard) / OED (Wiley UK) | AUTO | US↔UK variant dictionary (optimis→optimiz, aluminium→aluminum, towards→toward, modelling→modeling, favour→favor, acknowledgement→acknowledgment). Variant chosen by the stylesheet |
| 0.5/0.5a | Impose the author's majority style when ACT is silent | AUTO | **Majority-vote engine**: count variants per chapter (e.g., "electro-oxidation" vs "electrooxidation", citation format) and normalize to the most frequent one. Log the choice to the stylesheet word list |
| 0.6 | Anthologies: not mechanically edited | FLAG | Skip if the PB says so |
| 0.7 | Inclusive language | FLAG | Term list from *Global Inclusive Language Guidelines* (file not supplied; add when available) |

### 1. Punctuation & word styles
| Rule | What | Mode | How |
|---|---|---|---|
| 1.9a | Trademarks capitalized; verbs from trade names lowercase | AUTO/FLAG | Trademark list → capitalize; verb forms flagged |
| 1.10a | DE quotes „…“ with ‚…' nested | AUTO | Quote converter (EN mode: straight → curly “ ” ‘ ’; US punctuation inside the closing quote) |
| 1.16 | Lowercase after a colon (Wiley Standard), except proper noun / question / several sentences; displayed list items capitalized | AUTO+FLAG | Lowercase the first word after ":" when that word is in the dictionary as lowercase (not a proper noun, acronym or element symbol); flag multi-sentence cases |
| 1.16a | DE: capitalize after a colon before a full sentence | AUTO | German mode |
| 1.24a | DE abbreviations with thin space (z. B., d. h.) | AUTO | Regex list from the rule |
| 1.27 | Keep op. cit., ibid., loc. cit. | AUTO | Protect-list (never "fixed") |
| 1.46 | Foreign words: author's roman/italic; query if inconsistent | FLAG | Track italic state per foreign term (in situ, et al., vs., a priori); flag mixed use, or auto-normalize to the majority (title stylesheet: "in situ" roman) |
| 1.60 | Vague xrefs ("next chapter", "following section", "see above/below") → specific number; page refs ("p. 192") queried | FLAG | Regex for the phrases → AU query "Please give the chapter/section number" (c02 C2 is exactly this) |

### 2. Numbers & scientific units
| Rule | What | Mode | How |
|---|---|---|---|
| 2.1a/2.1b | DE decades "1980er-Jahre"; no apostrophe in eponyms (Gaußsches) | AUTO | German pack |
| 2.11b | DE units in square brackets in table headers | AUTO | Table header pass |
| 2.12 | Unit abbreviations take a singular verb ("12 kg is") | FLAG | Pattern: number + unit abbreviation + "are/were" → suggest a fix |
| 2.14 | Spell out a number that starts a sentence; reword if large | AUTO/FLAG | ≤ 100 or a simple number → spell out (num2words); large numbers or number+unit → flag "reword" |
| 2.15a/2.16a | DE numbers ≤ 10 spelled out; thin space in 5+ digit numbers (except postal codes/DIN) | AUTO | German pack; EN equivalent from the stylesheet ("spell out one through nine"; 12 000 / 1000) |
| 2.17a | DE ranges: "bis" in text, en dash in tables | AUTO | German pack. EN: hyphen range → en dash (20-30 → 20–30) |
| 2.24a | DE decimal comma | AUTO | German pack |
| 2.27a | DE "%" with a thin space | AUTO | German pack. EN (stylesheet): % closed up, "30–100%" |
| 2.28a | DE ordinals by manuscript convention | AUTO | Majority vote |
| 2.32 | Dates "2 October 2007"; no st/nd/rd/th; no numeric dates; keep ISO if consistent | AUTO | Parse 02.06.2026, 02/06/26, "June 2nd, 2026" → "2 June 2026"; weekday + comma; keep ISO if used consistently (c02 Acknowledgments) |
| 2.33 | DE postal codes 5 digits, no separator | AUTO | German pack |

**Additional scientific-unit rules** (from NIST/SI via ACT App. 1 + stylesheet; all AUTO): thin space between number and unit ("32mA" → "32 mA"); "80◦C"/"80°C" → "80 °C"; unit slash → negative exponent ("mS/m" → "mS m−1"); hyphen-minus → U+2212 in exponents ("min-1" → "min−1"); "8x8" / "8 x 8" → "8 × 8" with thin spaces; units of time spelled out in text ("240 min" → "240 minutes"; abbreviated only in tables, per 9.18).

### 3. Hyphens, en rules, em rules
| Rule | What | Mode | How |
|---|---|---|---|
| 3.2 | Minimal hyphens in noun compounds; close prefixes (nonlinear, cooperative, coordinate) but keep "non-" in multi-hyphen compounds; hyphenate where closing is absurd (cross-section, semi-infinite) | AUTO | Prefix rule: non-/co-/re-/pre-/anti-/multi-/inter- + word → closed, **except** when the next letter is the same vowel (semi-infinite, re-entry), a capital letter, a digit, or the word is already hyphenated (non-profit-making). Exception list + M-W lookup (c02: non-conductive → nonconductive, co-deposition → codeposition) |
| 3.2 (compound adjectives) | Hyphenate compound modifiers before a noun (energy-efficient process, boron-doped diamond, lab-scale study) | AUTO+FLAG | Whitelist from the title word list; POS-based guess (adj/noun + participle before a noun) → flag only |
| 3.12 | En rule linking distinct items (gas–liquid, electrode–electrolyte, north–south) | AUTO | Paired-term list + heuristic: two independent nouns joined by a hyphen before an interface/ratio/transition noun (EC-EO → EC–EO, space-time yield → space–time) |
| 3.12a/3.13a/3.14a | DE: hyphens in compounds and person-name links; en rule with fixed spaces for parenthesis | AUTO | German pack |
| 3.13 | En rule between two person names (Michaelis–Menten, Robinson–Smart) | AUTO | Eponym list (Michaelis–Menten, Butler–Volmer, Lineweaver–Burk, Langmuir–Hinshelwood, Stern–Volmer…) + pattern of two capitalized surnames before kinetics/equation/theory/model/mechanism |
| (stylesheet) | Em rule closed for parenthetical dashes; " - " / " -- " → "—" | AUTO | Regex |

### 4–7. Formatting, parts, chapters, headings
| Rule | What | Mode | How |
|---|---|---|---|
| 4.1 | Italicize titles of publications, films, games, ships | FLAG | Known-title detection is weak; flag quoted titles / *The Lancet*-style journal names in text |
| 5.1a | DE parts numbered with Roman numerals | AUTO | Part-heading pass |
| 7.1a | DE headings numbered to level 3 (level 4 optional) | AUTO/FLAG | Heading-level check |
| (stylesheet) | Heading casing: ALL CAPS → title case; ≤4-letter minor words lowercase; lowercase after a hyphen; no end period | AUTO | Uses the docx heading styles (`1 hd`/`2 hd`/`3 hd`). c02: "2.1 INTRODUCTION" → "2.1 Introduction" |
| (checklist) | Heading numbering sequential; no lone subsection | FLAG | c02 C1 (only 2.3.4.1) |

### 8–9. Figures & tables
| Rule | What | Mode | How |
|---|---|---|---|
| 8.3a / 8.11a | DE "Abb." in captions; abbreviated in text except at sentence start | AUTO | German pack |
| 8.9b | Uncaptioned figures allowed | — | No action |
| (stylesheet) | "Fig. 2.1." → "Figure 2.1"; callouts "Figure 2.4a,b"; part labels (a)(b); caption sentence case with end period | AUTO | c02 |
| (checklist) | Every figure/table cited in order; no callout to a missing number | FLAG | c02 C4, C11, C12 |
| 9.3a / 9.19a | DE "Tab." in captions/xrefs | AUTO | German pack |
| 9.8 | Units in the column head/title, not repeated in cells | AUTO/FLAG | If every cell in a column ends with the same unit → strip and move to the header; otherwise flag |
| 9.9 / 9.9a | Column/stub heads sentence case, no periods; first letter of each cell capitalized unless hard lowercase (pH, e−) | AUTO | Protect-list for hard lowercase (pH, mRNA, e−, symbols) |
| 9.9b | DE table cells: only nouns capitalized | FLAG | Needs German POS tagging |
| 9.12 | Unit conversions → table footnote | FLAG | |
| 9.18 | Time units in tables: s, min, h, d, wk, mo, yr; no plural "s" | AUTO | Table-only pass ("hrs" → "h", "mins" → "min", "days" → "d") |

### 10–13. Notes, lists, quotes, appendices
| Rule | What | Mode | How |
|---|---|---|---|
| 10.8 | References embedded in notes → own section | FLAG | Detect a reference pattern inside footnotes/endnotes (c12 has endnote refs, per the JS) |
| 10.9 | Complex tables/lists in notes → appendix | FLAG | Table/list markup inside a note |
| 11.1 | List introduced by a colon | AUTO | Lead-in paragraph before a list ending without punctuation → add ":" |
| 11.2 | Items ≤ 5 words: no end punctuation; mixed lengths: periods on all items | AUTO | Word count per list item |
| 11.3 | List continuing a sentence: last item ends with a period; free-standing list: no final period | AUTO | Decided by the lead-in (ends ":" mid-sentence vs. a box) |
| 11.3a | DE list punctuation | AUTO | German pack |
| 11.5 / 14.1.20 | Inline enumerators: "1) 2)" → "(i) (ii)" / "(a) (b)" in maths-heavy titles | AUTO | c02 §2.2.2.1, §2.3.4.1 |
| 12.2a | DE block quotes keep quotation marks | AUTO | |
| 13.1 / 13.8 | Appendix at end of chapter/book; each titled and in the TOC | FLAG | Structure check |

### 14. Subject-specific
**14.1 Maths/physics**: these are run-level formatting rules (italic/roman/bold), applied as `w:rPrChange` tracked format changes.
| Rule | What | Mode | How |
|---|---|---|---|
| 14.1.1 | Single-letter variables italic; uppercase Greek roman; two-letter variables roman | AUTO (inline text) / FLAG (OMML equations) | Symbol detection: single Latin letters defined in a "where X is…" clause → italic across the chapter. Uppercase Greek → roman. Multi-letter names (KE) → roman |
| 14.1.2–14.1.5 | Vectors bold, variable vectors bold-italic, no arrows; matrices bold caps | FLAG | Detect arrow accents (U+20D7 / OMML acc) → flag |
| 14.1.6a/b | Word/abbreviation sub/superscripts roman (x_min); numeric roman; running indices italic | AUTO | Subscript runs of ≥ 2 letters → roman |
| 14.1.7 / 14.1.8a / 14.1.8b | Differential d, π, e roman; physical constants (c, h, k) italic | AUTO/FLAG | Pattern "d" + variable in equations → flag |
| 14.1.12 / 14.2.6 / 14.3.1 | Stacked fractions in display; solidus/negative exponent inline | FLAG | Inspect OMML `m:f` vs. linear fraction |
| 14.1.17 | Numbered definitions: double numeration | AUTO | Renumber "Definition 3" → "Definition 2.3" when PB = double numeration |
| 14.1.21 | nonparametric, nonlinear, coordinate (closed) | AUTO | Part of the 3.2 prefix list |
| 14.2.10 | Equation numbers only if cross-referenced; renumber from 1 | FLAG | Find uncited equation numbers |
| 14.2.4 / 14.2.5 | Punctuate equations in maths titles; **no** punctuation in chemistry/engineering titles | AUTO | This title (chemistry): strip trailing ",." from display equations; "Where" → "where" after an equation |
| 14.2.8 | Fence order {[()]}; missing closing bracket → query | AUTO/FLAG | Bracket-balance checker on equations and text (c02 C10; Table 2.1 "Ni(s" → "Ni(s)") |
| 14.2.10 DE | "Gl. (1.1)"; "mit:" for symbol lists | AUTO | German pack |
| 14.3.2 | Don't break inline equations | FLAG | |

**14.4 Chemistry** (very relevant to this title):
| Rule | What | Mode | How |
|---|---|---|---|
| 14.4.1 | Charges as right superscript (Ca2+ not Ca++), charge after other superscripts, subscript atom counts (H2O, SO4²⁻), centered dot for adducts (Na2SO4·10H2O), oxidation states "iron(II)" closed up, isotope left superscript | AUTO | Chemical-formula tokenizer: recognize element-symbol sequences, then set digits after an element/closing paren → subscript and charges → superscript (fixes "H2O" typed flat, "Ca++" → "Ca²⁺"). Hydrate " 12H2O" → "·12H2O" (c02). "iron (II)" → "iron(II)" |
| 14.4.2 | Inorganic compounds not hyphenated ("sodium-hydroxide solution" → "sodium hydroxide solution") | AUTO | Compound-name list (cation + anion words) |
| 14.4.3 | Organic suffix names written as one word | FLAG | Spell-check against a chemical dictionary |
| 14.4.4b–f | Italic locants N-, O-, S-; italic cis-/trans-/o-/m-/p-/n-/sec-/tert-; small-cap D-/L-; iso/neo/cyclo roman and closed up | AUTO | Regex on prefix + hyphen + chemical name → italic run (roman when used generally, e.g. "a cis isomer" with no hyphen) |
| 14.4.5 | Multiplying prefixes closed (di, tri, bicyclo[2.2.1]) | AUTO | |
| 14.4.6a | poly + monomer closed; parentheses for complex names "poly(vinyl chloride)" | AUTO | "poly vinyl chloride" → "poly(vinyl chloride)"; "poly-styrene" → "polystyrene" |
| 14.4.7a | "1.5 M HCl" with thin spaces; roman M/N/F; italic m (molal); no hyphen ("1.5-M" → "1.5 M") | AUTO | |
| 14.4.7b | Percentages state the basis (10% w/v) | FLAG | % next to a compound without w/v, v/v, wt% |
| 14.4.8 | Word subscripts roman (H_acid); thin space after a molecule count "3 KCl" | AUTO | |
| 14.4.9a | State symbols on the line: H2O (g)/(l)/(s)/(aq), not subscript | AUTO | Subscripted "(aq)" → baseline (c02 Table 2.1) |
| 14.4.9b | ΔH with a capital delta (not a triangle △) | AUTO | △/∆ → Δ before a thermodynamic symbol |
| 14.4.13 | Formula/name spelled out at first occurrence per chapter | FLAG | First occurrence of each formula without a name in parentheses → query |
| 14.4.14 | Me → CH3; MeCl → CH3Cl | AUTO | Only in chemical contexts (adjacent to element symbols) |

**14.5 Life sciences**: genus/species italic (14.5.9) AUTO via a taxonomy list (GBIF/NCBI names) and the stylesheet ("Clostridium acetobutylicum"); higher taxa roman (14.5.9) AUTO; abbreviate the genus after first use "B. marinus" with a thin space (14.5.11) AUTO with a per-chapter first-mention tracker; modifiers ssp./var./cv. roman (14.5.10) AUTO; derived adjectives roman lowercase (14.5.12) AUTO; bacterial taxa italic (14.5.18) AUTO; vernacular bacteria roman lowercase (14.5.20) AUTO; virus taxa italic/vernacular roman (14.5.22/23) AUTO with an ICTV list; gene names italic / protein roman (14.5.25/26) FLAG (ambiguous); US drug names (14.5.29) AUTO via a UK→US INN map; ® at first mention (14.5.30/31) AUTO; b.i.d./t.i.d. (14.5.32) AUTO; **14.5.34 Low Stress Handling® / Fear Free** AUTO fix + mandatory occurrence **log** (CSV); **14.5.35 physical therapy/physiotherapy** occurrence **log** (veterinary titles).

**14.6 Computing**: 14.6.0/14.6.6 **protect code**: skip all rules on paragraphs/runs in code styles or monospace fonts (AUTO guard, essential). 14.6.2 "datum" → "data" (FLAG). 14.6.22 "Carbide.c++" (AUTO). 14.6.27 Access/Excel/Word capitalized in software context (FLAG). 14.6.1/14.6.1b IEEECS/ISA term lists (AUTO once the lists are supplied).

**14.7 Didactic**: 14.7.1 identical section order across chapters (FLAG: compare chapter skeletons); 14.7.2 learning objectives: lead-in sentence + bullet list, max 8 (FLAG count/format); 14.7.7 glossary terms not used in the text → AU query (AUTO detection).

**14.8 Civil engineering (DE)**: 14.8.1 protect standard excerpts (DIN/EN) from edits (AUTO guard); 14.8.2–14.8.6 German term lists → direct find/replace dictionary (AUTO).

### 15. References
| Rule | What | Mode | How |
|---|---|---|---|
| 15.1.6 | "Further Reading" only for uncited references | FLAG | Cross-check citations ↔ list |
| 15.1.11 | Annotations on a new line under the item | AUTO | |
| 15.1.13 | Journal titles all abbreviated or all full within a chapter; article titles never abbreviated | AUTO | ISO-4 / CASSI abbreviation table; majority vote per chapter → convert the minority (c02: "Science of The Total Environment" → "Sci. Total Environ.") |
| 15.2.8 | "in press / submitted / forthcoming / in preparation" → query; only "accepted for publication" allowed | AUTO detect + FLAG | Also "preprint" (c02 refs 10, 35) |
| 15.2.8 suppl | Unpublished work only in text | FLAG | |
| 15.2.9 | Web refs need author/org, year, title, URL, accessed date; query if the date is missing | FLAG | URL reference parser |
| 15.2.9f/g | Domain-only URLs drop "http://"; deep links keep it | AUTO | URL parse: empty path → strip the scheme |
| 15.2.10–15.2.15 | Theses, newspapers, standards, patents, personal communication (text only) | FLAG/AUTO | Type classifier; "personal communication" in a reference list → query to move to text |
| 15.2.13a | "DIN" + fixed (non-breaking) space; no separator in numbers | AUTO | |
| 15.2.22 | Place of publication optional | — | No action |
| 15.3/15.4 Vancouver/Harvard | "Addressed in Mechanical Editing" | N/A-ME | But **this title's stylesheet** needs: ", " instead of " and " before the last author; all authors listed; initials before surname; "DOI:" → https://doi.org/; en-dash page ranges. All AUTO (c02 matched on all 55 refs) |
| 15.5.0 | LaTeX mnemonic refs → Vancouver/Harvard | FLAG | |
| (checklist) | Duplicate references; citation ↔ list mismatch; author name in "X et al. [n]" ≠ ref n | AUTO detect + FLAG | c02 C16, C22 |

---

## Tool design: Python GUI driving the open Word document

### How it works
1. The user opens `c02.docx` in Word, then starts `python act_gui.py`.
2. The GUI attaches to the running Word (`win32com.client.GetActiveObject("Word.Application")`) and shows the active document's name, with a dropdown when several are open.
3. The GUI turns on `doc.TrackRevisions = True` and sets the revision author name (configurable, e.g. "ACT-Auto" or the editor's own name).
4. The user picks a **title profile** (US/UK, EN/DE, subject chemistry/maths/life sciences, reference style, color K), loaded from a YAML profile filled in from the stylesheet. Rules that don't apply to the profile are greyed out.
5. The user clicks a rule or group → **Scan** finds the hits → each hit is handled according to the rule's mode:
   - **AUTO**: apply straight away (tracked) and log it.
   - **CONFIRM** (rule is usually right but can be wrong, e.g. a 3.2 prefix close-up, 14.4.1 subscripting, 1.16 lowercase after a colon): **pause** → select and scroll to the hit in Word → GUI shows the context, the before → after change and the ACT rule text → buttons **Accept / Skip / Edit… / Accept all for this rule / Stop**.
   - **FLAG** (needs judgment, e.g. 1.60 vague xref, duplicate refs, 15.2.8 "in press"): **pause** → show the hit and a pre-drafted AU: query in an editable text box → **Insert query / Skip / Stop**.
6. Each rule click is wrapped in one Word undo record (`Application.UndoRecord.StartCustomRecord("ACT 3.2")`), so Ctrl+Z in Word undoes the whole run.

### GUI layout (pywebview)
The window is `ui/index.html` + `app.js` + `style.css`, loaded by `webview.create_window(..., js_api=Api())`. The JS calls `pywebview.api.scan(rule_ids)`, `next_hit()`, `decide(action, edited_text)`, `insert_query(text)` and `stop()`. The Python backend pushes progress and pauses into the page with `window.evaluate_js(...)`. **COM threading:** all Word COM calls run on one dedicated worker thread (`pythoncom.CoInitialize()` there). The UI thread only puts commands on a queue, and pauses are a blocking queue wait on the worker side.
```
┌ ACT CE Assistant ─────────────────────────────────────────────┐
│ Document: [c02.docx ▼]  Profile: [26-2499 Saji ▼]  Author: [ACT-Auto] │
├───────────────────────────┬───────────────────────────────────┤
│ Rule tree (checkbox list) │ Review panel (appears on a pause)  │
│ ▸ 0 General / spelling    │ Rule 3.2 – Hyphens (prefix close)  │
│ ▸ 1 Punctuation           │ Context: "...in a non-conductive   │
│ ▸ 2 Numbers & units       │   case. These may be open..."      │
│ ▸ 3 Hyphens & dashes      │ Change: non-conductive → nonconductive│
│ ▸ 7 Headings / 8 Figures  │ [Accept] [Skip] [Edit…] [All] [Stop]│
│ ▸ 9 Tables / 11 Lists     │ Query text (FLAG): [AU: ...      ] │
│ ▸ 14.1 Maths 14.4 Chem    │                                    │
│ ▸ 15 References           │ Progress: 3/12 hits                │
│ [Run selected] [Run all]  │ Log: 34 applied, 5 skipped, 2 queries│
└───────────────────────────┴───────────────────────────────────┘
```

### Package layout
```
act_tool/
  act_gui.py            # pywebview launcher + Api class (js_api) + COM worker thread/queue
  ui/                   # index.html, app.js, style.css: rule tree, review panel, progress, log view
  word_bridge.py        # pywin32 wrapper: attach to the open doc, iterate paragraphs/tables/footnotes,
                        #   style lookup, select+scroll (Range.Select, ActiveWindow.ScrollIntoView),
                        #   tracked replace (Range.Text = ...), tracked format (Font.Italic/Superscript/Subscript),
                        #   Comments.Add(range, "AU: ..."), UndoRecord, ScreenUpdating toggle
  engine.py             # loads rules, runs scan → yields Hit(range_start, range_end, old, new, rule, mode, query)
  rules/
    act_en.yaml         # one entry per ACT rule: id, title, ACT text, mode (AUTO/CONFIRM/FLAG),
                        #   scope (styles/tables/refs/equations), regex or python handler, replacement, query template
    act_de.yaml         # German-language rules (enabled by the profile)
    profiles/26-2499.yaml
    lexicons/           # us_uk.tsv, prefixes.tsv, en_dash_pairs.tsv, eponyms.tsv, journal_abbrev.tsv,
                        #   chem_prefixes.tsv, taxa.tsv, trademarks.tsv, protected_terms.tsv, de_terms.tsv
  handlers/             # rules too complex for regex: chem_formula.py (14.4.1), dates.py (2.32),
                        #   references.py (15.x, duplicates, citation cross-check), headings.py,
                        #   lists.py (11.x), tables.py (9.x), xref_check.py (figure/table callouts)
  guards.py             # skip code styles/monospace (14.6.0), standard excerpts (14.8.1), URLs/DOIs,
                        #   equations (Range.OMaths), quotations, field codes
  logs/                 # per-document CSV: time, rule, old, new, action (applied/skipped/queried);
                        #   14.5.34 / 14.5.35 term logs
```

### Key technical points
- **Matching on live Word text.** For each paragraph, read `para.Range.Text`, run the regex/handler in Python, then map each hit back to a Word range: `doc.Range(para.Range.Start + offset, ...)`. Apply edits **from the end of the paragraph backwards** so earlier offsets stay valid. Re-check that the range text equals the expected old text before editing (offsets can drift because of fields or hidden text); if it doesn't match, fall back to `Range.Find` within the paragraph.
- **Minimal edits.** Replace only the changed characters (a diff of old vs new), so Word shows small tracked changes (e.g. only "–" replaced, not the whole word) and keeps the run formatting.
- **Formatting rules** (14.1 italics, 14.4 sub/superscripts, 14.5 taxa italics, callouts un-bolded) use `Range.Font.*`, so they appear as tracked formatting changes (`doc.TrackFormatting = True`).
- **Scope by style.** Read `para.Style.NameLocal` (`Refs`, `Text`, `1 hd`, `Fig num`, `T title`, `DispEq`, `KWD txt`, `Chap auth`, `Affiliation`) and `Range.Information(wdWithInTable)` so each rule runs only where it should.
- **Already-tracked text.** The input carries earlier "Tagging QC" revisions. Work on the current visible text (`ActiveWindow.View.RevisionsFilter.Markup = wdRevisionsMarkupNone` with view = final) so deleted text is not matched.
- **Speed.** Auto mode turns off `ScreenUpdating` and re-enables it before each pause. A paragraph-text cache is refreshed after edits.
- **Precision first.** A rule ships as AUTO only if it made no wrong edits on the test chapter. Otherwise it ships as CONFIRM.
- **Dependencies:** `pywin32` (install; Word COM), `pywebview` (install; uses the Edge WebView2 runtime that ships with Windows 11), PyYAML (installed). Optional `num2words` for 2.14.
- **Location:** `C:\Users\TTS\Documents\ccoopyeediitiing\act_tool\`. Tests run on copies in a `test_runs/` folder; `input/` and `output/` are never modified.

## Build order
1. `word_bridge.py` + a minimal GUI: attach to Word, list paragraphs, apply one tracked replace, add one comment, select/scroll, and one pause → Accept/Skip loop. This proves the whole flow on rule 3.12 (en dash).
2. Rule YAML format and engine. Port the bulk rules: 2 numbers/units, 3 hyphens/dashes, 0.4 US spelling, 15 references (most of the c02 edits).
3. 14.4 chemistry and 14.1 maths formatting, 9 tables, 11 lists, headings and figure callouts.
4. FLAG rules with query templates (1.60, 2.12, 14.4.13, 15.2.8, duplicate refs, citation/figure cross-checks).
5. Profiles, logs, the 14.5/14.6/14.7/14.8 rules and the German pack.

## Verification
1. **On the sample:** open a copy of `input/26-2499/Files for CE/c02.docx` in Word and run all rules (Accept every CONFIRM). Save it, then compare its final text with `output/c02.docx`, paragraph by paragraph, using the docx dump script. Report per rule ID: the copyeditor changes reproduced, the copyeditor changes missed, and any extra edits made by the tool.
2. **Rule tests:** a `tests/act_examples.docx` with the ACT examples (cross-section, nonlinear, Michaelis–Menten, 2 October 2007, Na2SO4·10H2O, 1.5 M HCl, poly(vinyl chloride), B. marinus, www.wiley.com). A pytest suite runs the engine on plain strings (no Word needed) and checks the expected output.
3. **Interaction:** check by hand that a pause selects the right text in Word, that Skip changes nothing, that Edit inserts the user's text, that Stop leaves the document consistent, and that one Ctrl+Z undoes a whole rule run.
4. Accept All Changes in Word gives clean text, and all revisions and comments show the configured author.

---

## Implementation notes (decisions made at build start)

### Environment
- Python 3.12, Word 16 (Word.Application.16), Windows 11. Installed: `pywin32`, `pywebview`; already present: PyYAML, PyMuPDF.
- Code lives in `act_tool/`. Sample files in `input/` and `output/` are read-only; tests work on copies in `test_runs/`.

### Hit model (what every rule returns)
`Hit(rule_id, para, start, end, old, new, mode, query, fmt, new_fmt, note)`
- `para` = paragraph index; `start/end` = offsets in the paragraph's **visible** text (tracked deletions removed).
- `new` = replacement text (None = formatting-only hit). `fmt` = [(start, end, {italic/bold/subscript/superscript: bool})] on existing text.
- `new_fmt` = formatting for parts of the inserted text (e.g. superscript "−1" in "mS m−1").
- `mode` = AUTO | CONFIRM | FLAG. `query` = drafted AU: text for FLAG hits.

### Visible text ↔ Word position mapping
- For each paragraph: take `Range.Text`, then remove the ranges of tracked **deletions** (`Range.Revisions`, Type = 2). This gives the visible text plus a position map (visible index → document position). Rules never match deleted text, including the existing "Tagging QC" revisions.
- Before each edit, re-read the paragraph by index (also covers manual edits the user makes during a pause). Shift the hit by the cumulative change from edits already applied in that paragraph, and check that the text still equals `old`. If not, search nearby; if still not found, skip the hit as "stale" (logged).
- Edits are kept minimal: the common prefix/suffix of old and new is trimmed, so Word tracks only the changed characters.

### Rule kinds
- **Paragraph rules** (regex/handler per paragraph, scoped by paragraph *role*).
- **Document rules** that need the whole chapter: figure/table/citation cross-checks, duplicate refs, abbreviations at first use, inline list sequences across paragraphs, repeated sentences, heading structure.
- **Format-aware rules** ask `ctx.font(para, s, e)` (Word: `Range.Font`; offline tests: run formatting parsed from the docx XML).

### Paragraph roles (from style names, overridable in the profile)
chapter_number, chapter_title, author, affiliation, corresp, abstract, keywords_title, keywords, heading(level), text, fig_label, fig_caption, table_label, table_caption, table_cell, equation, ref_title, reference, list, code, other.
The 26-2499 template styles (`Chap num`, `Chap title`, `Chap auth`, `Affiliation`, `Corpstxt`, `Abs Para`, `KWD txt`, `1 hd`…`4 hd`, `Text`, `Fig num`, `Fig title`, `T num`, `T title`, `DispEq`, `Ref title`, `Refs`) are mapped. Generic Word styles (Heading 1–4, Caption, Bibliography, List Paragraph, Normal) are also covered.

### GUI ↔ worker
- pywebview window (`ui/index.html`, `app.js`, `style.css`) with a `js_api` class.
- One COM worker thread owns Word (`pythoncom.CoInitialize`). The API puts jobs on its queue.
- The UI **polls** `poll()` every ~250 ms to get status, progress, new log lines and the current pause.
- A pause blocks the worker on a decision queue; `decide(action, text)` resolves it.
- Options: **Review everything** (AUTO behaves like CONFIRM); **Accept all without asking** (CONFIRM behaves like AUTO and FLAG queries are inserted without a pause).
- Each applied batch between pauses is one Word undo record ("ACT <rule id>").
- Revision/comment author: the profile's author name, applied by temporarily setting `Application.UserName` and restoring it on exit.

### Offline test harness
- `tests/docx_snapshot.py` builds the same paragraph snapshot (visible text, roles, run formatting) straight from a `.docx` file, so no Word is needed.
- `tests/simulate.py` applies all hits as if every one were accepted, then compares the result paragraph by paragraph with the accepted text of `output/c02.docx`. It reports, per rule: changes reproduced, changes missed, and extra edits.
- `tests/test_rules.py` (pytest) checks each rule against the ACT examples.

## Fixes from reviewer feedback on c02 (26_2499_Feedback.docx, 2026-12-15)
Point 16 of the feedback (art manuscript comments) is out of scope, at the user's request.

### Setup
- F1. **Default author "CE"** for tracked changes and queries (GUI default, profiles `author: CE`, runner fallback).

### Chemistry and equations (14.1 / 14.4)
- F2. **Spacing in chemical equations:** no space inside a formula (`H2 O` → `H2O`), one space around `+ → ⇌ ⇄ =`, state symbol closed up to its species (`Cu2+ (aq)` → `Cu2+(aq)`), applied the same way everywhere (text, table cells, DispEq).
- F3–F7. **Equation styling inside Word equations (OMML)**, as tracked format changes. A new rule group "Equations" works on `doc.OMaths` runs:
  - words and multi-letter names (rate, max, min, exp, ln, d…) → roman (F3);
  - element symbols, molecules and ions (Fe³⁺, Fe(OH)₃, H₂O, OH⁻, MnO₂, Mn) → roman, including when used as subscripts (M_MnO2) (F4, F7); the same in inline text subscripts;
  - single Latin letters and lowercase Greek letters stay italic; uppercase Greek roman;
  - `.` between two variables → `·` (F6);
  - a reaction whose product element doesn't balance against the reactants (e.g. `Mnⁿ⁺ + ne⁻ → M`) → AU query (F5).

  Equations stay locked against text rules. Only this rule group touches them.

### Query policy (AI and rules)
- F8. **Inclusive language:** make the replacement (master → basis/main, slave → secondary, blacklist → blocklist, manpower → workforce…) as a tracked change and add an AU query asking the author to confirm. Same for AI-INCL when Gemini gives a replacement.
- F9–F12. **No unnecessary queries.** Gemini must not query missing references, section logic or openings, abbreviation expansion in Acknowledgments/funding text, or confirmation of routine edits. The date rule (2.32) edits without a query. Any AI query matching those patterns is dropped in code as well.
- F13. **Clear misspellings are corrected directly** (AI-GRAMMAR edit, e.g. Wadonga → Wodonga), not queried.
- F14. **Faulty parallel structure / unclear list sentences are rewritten** as an edit (new AI check AI-PARALLEL, edit kind, larger rewrite allowance), not queried.

### Citations against the reference list
- F15. **"Name et al. [n]" / "Name and et al. [n]"** is checked against reference n. With 1 author → "Name"; 2 authors → "Name and Other"; 3 or more → "Name et al.". Also fixes "and et al.". The surname must match reference n's first author, otherwise AU query.

### Bugs found by the multi-document test (tests/variety_test.py)
- B1. Hyperlink field results: display text edited → hyperlinks are locked as well (their text is the author's link label).
- B2. Legacy .doc: "Call was rejected by callee" → retry COM calls that Word rejects while busy (message filter / retry wrapper), check that early binding is safe.

### Status (2026-12-15): all fixed
- Done: F1, F2 (`14.4-eqsp`), F3–F7 (`14.1-EQ`, `14.4-EQBAL` in `rules/equations.py`; Word doesn't track formatting
  inside equations, so each fix is a tracked replacement of the equation run), F8, F9–F14, F15, B1, B2, plus a clear
  error for documents protected against editing.
- Found while testing: surname-first references separated by commas (`Liu, A., Zhang, B., …`) were read as one
  author (would have turned "Liu et al." into "Liu"), and journal abbreviations (`J. Chem.`) could be read as an
  author → both fixed. The offline reader now locks equations like live Word (c02 precision 83.9% → 90.5%).
- Tests: `tests/test_feedback_fixes.py` (offline), `tests/eq_live_test.py` (Word equations: change, track, reject).

## Validation report (Excel), like Corrected_Style_Rules_26-2499.xlsx (built 2026-12-18, released in 1.1.0)

Goal: Margo checks a copyedited chapter against the title's rules and writes an Excel report in the layout of the
manual sample.

### What the sample is
- 18 category tabs (Case, Italic-Roman, Figures, Space, Dash-Hyphen, Colon, Comma, References, Citations, Chemical
  formula, Affiliations, Corresponding author, Keywords, Tables, Equations, Numbers-Dates, Other rules, Queries) with
  170 rule rows, plus a hand-added tab "updated instruction" with 2 rows (remove bold in callouts; lowercase the
  words of an expanded abbreviation).
- Columns: Item | What to do | Before | After | Track changes. The last one is a picture of the tracked change.
- It is a rule sheet with examples, not a list of everything found in one chapter: only 9 of its 120 plain-text
  "Before" examples occur in the c02 input.

### Measured starting point
- Sample rows run through Margo's rules: of 120 plain-text examples, 58 give the sample's "After" (ignoring
  sub/superscript and space type), 23 partly, 1 raises a query, 38 nothing. The examples are fragments without
  context, so some of these misses are not real; each one is checked in a full sentence in step V1.
- c02: 352 of the 422 text differences between input and output (83%) touch a Margo rule hit. The rest are mostly
  grammar and content edits with no style rule behind them.
- c02 after copyediting: 60 remaining hits (31 edits, 1 format, 28 queries). 25 of the 31 edits come from one rule
  (14.4-eqsp), so it needs checking before its hits can be reported as missed errors.

### V0. Fix first: bugs found while measuring
- **CIT-format (AUTO, on by default, in 1.0.5)** moves the period of "et al.": `Baker et al. [7] reported` →
  `Baker et al [7]. reported`.
- 2.15-spell (off by default): `2 October 2007` → `two October 2007`.
- 9.9: `mmol h−1` at the start of a table cell → `Mmol h−1`.
- OP-affil: `Sampletown 012-3456, Japan` → `Sampletown 012, Japan` (half of the postal code stays).

### V1. Rulebook
- `rules/report_rules.yaml`: one entry per sample row: tab, order, Item, What to do, example, Margo rule ID(s), and
  how it is checked (text, formatting, query, or by hand only).
- Add checks for rows Margo does not cover. Confirmed in full sentences: ± and = spacing, `64%-100%`, the state in
  non-US affiliations, `C═O` / `C─C` bonds, lowercase after a colon, serial comma. Still to confirm: ORCID format,
  several emails, reference initials (`A.B.`), centuries, millions, "3 times", sentence case in captions and
  column heads, bold callouts.
- Rows that need judgement (proper nouns, gene or protein, `10% HCl` basis) are marked for review, never decided
  silently.

### V2. Read both sides of the edit
- `revisions.py`: from one edited .docx, rebuild Before and After for the chosen author(s). Other authors' changes
  (Tagging QC in c02) count as part of Before. Includes formatting changes (133 in c02), which the current offline
  reader ignores, and comments.
- If changes were already accepted, the user picks the original file and the two files are compared.
- The open Word document is read through `WordOpenXML`, so unsaved edits count. To be proved first on a large file.

### V3. Validate
- Each finding gets one status:
  - **Correct**: the edit gives the same result as the rule.
  - **Missed**: the rule still finds the error in After.
  - **Wrong**: the edit breaks a rule, or the rule gives a different result.
  - **Review**: an edit with no matching rule, or an uncertain one.
- A touching position alone never counts as Correct; the resulting text or formatting must match.
- The document itself is never changed.

### V4. Review, then export
- "Validate" button next to Preview. Review findings are shown one by one: Confirm, Change category, Edit, Leave out.
- Export still works with open Review findings; they are labelled as such.

### V5. Excel writer
- `report_xlsx.py` (openpyxl): same tabs, order, columns, widths, fonts, colours and wrapped cells as the sample.
  Header rows frozen at A3 on every tab (the sample varies).
- Track changes pictures drawn with Pillow: deletions red and struck, insertions red and underlined, "Formatted: …"
  line for italic/roman/bold, real sub/superscripts.
- Two extra tabs: **Summary** (counts per tab and status, as formulas) and **All findings** (paragraph, rule, status,
  Before, After). The five sample columns stay as they are.
- Saved to a folder the user chooses; never overwrites an existing report.
- openpyxl and Pillow become part of Margo.exe: update requirements, the build script and THIRD_PARTY_NOTICES.md.

### V6. Prove the accuracy
- Every sample row with Before and After becomes a test in a full sentence: Before must be found and corrected to
  After, and After must raise nothing.
- c02: a hand-checked list of findings (made with the user) is the reference. Report precision and recall per tab.
- A check whose findings are not at least 95% right on the reference goes to Review instead of Correct/Missed/Wrong.
- Planted-error test: put known errors into a clean synthetic chapter and count how many are reported.
- c02 alone is too little evidence; a second edited chapter is needed before quoting a general accuracy figure.
- The report is opened in Excel and compared with the sample by eye.

### Order
V0 → V1 → V2 → V3 with V6 running from here on → V5 → V4 → build.

### Result (2026-12-18)
- V0–V5 built. c02: 476 findings (350 Correct, 19 Missed, 107 Review).
- Edits undone: 343 of 350 reported again (274 Missed, 69 Review). Edits damaged by one character (468 cases): no
  error called Correct.
- Sample rows: 89 of the 120 text examples reproduced exactly, measured on the bare fragments.
- Still open: hand-check of the c02 findings with the user, and a second edited chapter. TRUSTED and DOUBTFUL in
  validate.py stay empty until then.

### Decisions used
1. Rows are the findings of the chapter being checked, not a fixed rule sheet.
2. Correct edits are listed in the tabs together with the errors.
