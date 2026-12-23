---
name: english-intensive-reading
description: Turn a real English exam paper PDF into a self-contained offline intensive-reading HTML with clickable words, phrases, sentence grammar, passage analysis, questions with clickable options, and gap modes (seven-choose-five, cloze, sentence bank, grammar fill).
---

# English Intensive Reading

Build a single-file, offline English intensive-reading HTML from an exam paper PDF. Target high-school / CET-4 learners on low-spec Windows 7 machines with Firefox 115 ESR or Edge 109 (`file://`, no network, CDN, web fonts or external APIs).

Work in a separate project directory chosen by the user; do not write generated papers into this skill directory.

## Core Rules

1. **Faithful text.** Preserve printed wording, spelling, punctuation, paragraph order, headings, tables and printed Chinese glosses. Never rewrite or simplify the English. Remove only page headers, page numbers, watermarks, instructions and question blocks from the body.
2. **No guessing.** Mark unreadable text as uncertain and tell the user. Never invent words, options, or translations.
3. **Answers only from the paper key.** Record `answer` + `answerSource` (or `answer: null` + `answerNote` if missing — supported for reading, cloze, **and** grammar; `answersAvailable: false` for seven-choose-five). Never solve questions yourself or add `why`/`reasons`/`quote` in v3.
4. **Zero-fallback vocabulary workflow (`vocab_base.py` → `sense_sheet.py` → `validate.py`).**
   - **Never** write vocabulary from scratch, and **never** write a silent fallback loop like `senses[0]["context"] = True`.
   - Seed with `scripts/vocab_base.py` (uses cleaned `dict/dict_base.json` with reading-frequency POS order, automatic possessive handling, and safe `-es`/`-s` lemmatization). Fill only the few `未收录（需手写）` words; never create separate entries for possessives (`company's`) or stray option letters (`b`/`c`/`d`).
   - Run `scripts/sense_sheet.py --prefill` to lock unambiguous words (single-sense words, closed-class function words, and inflection/translation-locked words) deterministically at **0 token cost**.
   - Export ONLY the remaining ambiguous multi-sense words (covering **body + stems + options**) with `sense_sheet.py --only-unset`, return a compact `{lemma: sense_id}` map, and apply via `--apply`.
   - Add `collocations` (4–8 common collocations) and `special` + `contrast` (熟词生义) for **5–10 genuinely key verbs/exam words** per passage (check the non-first-sense list printed by `--apply`).
5. **Questions read like the passage.** Every stem and option needs a whole-sentence Chinese translation (`stemTranslation` / `translation`) and clickable tokens/phrases.
6. **Data before HTML.** Run `validate.py` before `build.py`. Fix JSON, never hand-edit generated HTML.
7. **Offline & honest reporting.** Verify zero external URLs / ES modules, and report honestly which browsers were actually tested.

## Fast Workflow

### 1. Inspect & transcribe
- Check PDF page count. If scanned (no text layer), render pages to images and read visually.
- Identify article kinds: `reading`, `seven-choose-five`, `cloze`, `bank`, `grammar`.
- Save article text to `work/src/<id>.txt`, keeping paragraph breaks, headings, tables and printed Chinese glosses. Crop any figure needed by questions as PNG/JPEG beside the JSON.

### 2. Author source JSON (`schemaVersion: 3`)
See `references/data-schema.md` and `references/example-source.json`.

1. **Draft article structure:** `paragraphs` (headings use `"kind": "heading"`), `sentences` (`translation`, `skeleton`, `components`, `grammar`, optional plain-string `tips`), `tables`, `passage` (`summary` + `structure` + `difficulties`), `phrases` (6–10 high-value phrases with 1 short bilingual `examples` item each), and `questions` / `sevenChooseFive` / `gaps`.
2. **Seed `vocab` from cleaned `dict/dict_base.json`:**
   ```sh
   python3 scripts/vocab_base.py work/src/<id>.txt -o work/vocab_base_<id>.json
   ```
   Merge into the article's `vocab` and add the few `未收录（需手写）` words (proper nouns, rare compounds).
3. **Deterministic prefill + explicit disambiguation (body + stems + options):**
   ```sh
   python3 scripts/sense_sheet.py data/articles/<id>.json --prefill
   python3 scripts/sense_sheet.py data/articles/<id>.json --only-unset -o work/senses_<id>.txt
   # Read the short compact table, write {"lemma": "sense_id"} map, then apply:
   python3 scripts/sense_sheet.py data/articles/<id>.json --apply work/senses_<id>_map.json
   ```
   - Use `senseOverrides` when the same word takes two distinct senses across different sentences.
   - Review the non-first-sense checklist printed by `--apply` and add `special` + `contrast` for real 熟词生义.
   - Enrich 5–10 key verbs/exam words with `collocations`.

### 3. Validate & Build
```sh
python3 scripts/validate.py data/articles/*.json
python3 scripts/build.py data/articles/*.json --out dist/paper.html --title "试卷标题"
```
- `validate.py` enforces **both** structural/hygiene checks (`reader_data.py`) **and** four deterministic semantic gates:
  1. **Translation × context-sense cross-check** across body sentences, question stems, and options (blocks silent first-sense mislabeling such as `film → 电影` when the translation says `薄膜`).
  2. **Inflection × context-POS conflict check** (blocks verb inflections like `initiated`/`returned`/`polished` labeled on `n.`/`adj.`/`int.`, and plural nouns labeled on `adj.`).
  3. **Function-word & bizarre-POS check** (blocks `a → abbr.`, `my → int.`, `we/you → n.`, `come → int.`).
  4. **Vocab hygiene check** (blocks stray option letters `b`/`c`/`d`, separate possessive lemmas, `[U]`/`[计]` tags, and transliteration residue like `(日)部(姓)` / `威妥玛`).

## Gap Kinds Quick Reference
- **seven-choose-five:** `[[36]]` markers in body + `sevenChooseFive.options` (A–G) + `answersAvailable`.
- **cloze (`kind: "cloze"`):** `[[41]]` markers + one question per gap with A–D options and `answer` (or `null` + `answerNote`).
- **bank (`kind: "bank"`):** `[[36]]` markers + shared `gaps` options block.
- **grammar (`kind: "grammar"`):** `[[56]] (word)` in text + question `hint`, `answer`, `answerZh` (or `answer: null` + `answerNote`).

## Parallel Authoring (Whole Papers)
For a multi-article paper, dispatch parallel subagents (2–3 batches or 1 per article) right after reading the PDF:
- Give each subagent its transcribed text, `schemaVersion: 3` rules, and the exact pipeline: `vocab_base.py` → `sense_sheet.py --prefill` → `sense_sheet.py --only-unset` → `sense_sheet.py --apply` → `validate.py` (must exit `0`).
- The main agent runs final `validate.py` + `build.py` across all articles and verifies zero external links.

## Local Word List (`dict/dict_base.json`)
`dict/dict_base.json` holds ~7,033 cleaned words (~2.1 MB) merged from Youdao 初中/高中/四级/六级 wordbooks with domain tags, transliteration/Wade-Giles noise, and `v&vi` prefixes stripped, and POS ordered by reading frequency. `build.py` embeds it into the HTML for fallback lookup.

## Browser Baseline
Classic script, no ES modules, no `fetch`, no optional chaining, no external assets. Target Firefox 115 ESR / Edge 109 on Win7.
