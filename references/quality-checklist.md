# Quality checklist

## Authoring workflow

- [ ] One sample article was authored first, validated and built, and reviewed
      for function-word pos, form labels, focus-verb collocations, 熟词生义 and
      phrase examples before the rest of the paper was dispatched.
- [ ] `vocab` was seeded by `scripts/vocab_base.py` from `dict/dict_base.json`,
      then edited in two passes: one context sweep over every entry, then
      collocations/contrast for the 15–20 focus words only.
- [ ] No entry is a placeholder, an untouched script row or an empty template.
- [ ] The sample article is the shape/depth reference given to subagents.

## Text fidelity

- [ ] Article wording, spelling and punctuation match the PDF.
- [ ] `AI` is not `Al`; `£` is not `f`; `70%–80%` is not `70%-80%` if the paper
      prints an en dash.
- [ ] Paragraph order, headings and tables match.
- [ ] Chinese glosses printed in the paper are preserved.
- [ ] No header, page number, watermark or question text leaked into the body.
- [ ] Every sentence in the body is covered by a sentence object.
- [ ] Questions and options are complete and in the printed order.
- [ ] Every stem has a whole-sentence Chinese translation (`stemTranslation`).
- [ ] Every option has a Chinese translation; every option word is clickable.
- [ ] Option and stem phrases are marked and open the phrase panel.
- [ ] Clicking an option letter or the blank area around its text opens the
      whole-option panel with its Chinese translation; clicking a word inside
      the option also shows the complete option and translation in the word panel.
- [ ] Clicking a question number or the stem's blank area opens the question
      panel; clicking a stem word shows the whole stem and its translation.
- [ ] Every answer traces to a printed key or a teacher's confirmation
      (`answerSource`).
- [ ] The answer block under the question group reads `题号. 字母（选项原文）`.
- [ ] Unanswered questions carry no answer analysis; gap letters are unique.
- [ ] Cloze gaps match the question numbers and each gap has its own option set.
- [ ] Grammar prompts print as `(word)` after the gap and match `hint`; every
      answer has `answerZh`.
- [ ] Figures exist, stay inside the JSON folder, and show the printed chart or
      map rather than a redrawn approximation.

## Vocabulary

- [ ] Every English token (including `a`, `the`, `of`, inflected forms) is
      clickable.
- [ ] Each token shows a meaning that fits its sentence.
- [ ] Repeated words with different senses use `senseOverrides`.
- [ ] 熟词生义 is marked and the contrast is explained.
- [ ] Inflected forms show the lemma and the form label.
- [ ] Common senses are one-line glosses with no example; only the contextual
      sense may carry one.
- [ ] Phrases, collocations and confusables are relevant, not padding.
- [ ] Vocabulary is graded: roughly 15–20 tier-3 focus words, not every entry
      written to the same template.
- [ ] Tier 1 function words and proper nouns have pos + IPA + one contextual
      gloss only, with no forced collocations or extra senses.
- [ ] Tier 2 ordinary words have the contextual sense + 1–2 high-frequency
      senses; rare technical senses are dropped.
- [ ] Tier 3 focus verbs list 6–10 collocations as meanings (`text` + `zh`).
- [ ] The table was seeded with `scripts/vocab_base.py` and then edited: every
      entry passed the context sweep (context sense first, senses trimmed to its
      tier). No script row is left untouched.
- [ ] No dictionary residue: no `[计]`/`[化]`/`[医]` tags, no detached “人名”, no
      mechanical lemma (`Pershing → persh`, `number → numb`, `can → 装罐`).
- [ ] Lemma, pos, gloss, collocations and examples are our own teaching copy; the
      base table may supply IPA and candidate senses.
- [ ] `inflections[].label` matches the main pos: nouns never “第三人称单数”,
      verbs never “复数”.
- [ ] Glosses make sense to a high-school / CET-4 reader and are ordered by exam
      frequency.

## Phrases

- [ ] Continuous phrases highlight as a whole.
- [ ] Non-contiguous phrases highlight all parts and open one analysis.
- [ ] Every selected phrase has 1–2 bilingual examples (`en` + `zh`); none is
      empty.
- [ ] Related expressions (`extensions`) are meanings only, no examples.
- [ ] A word inside a phrase opens the phrase first; the phrase panel has a
      second click for the word and Back returns.
- [ ] Overlapping phrases can be switched from the phrase panel.
- [ ] No ordinary two-word combination is marked as a fixed phrase.

## Sentences and passage

- [ ] Every sentence has translation and skeleton; components where useful.
- [ ] No `layers` blocks are authored; the reader no longer shows them.
- [ ] Long sentences have layered analysis; simple sentences stay simple.
- [ ] Components highlight the correct original span.
- [ ] Clauses, non-finite verbs, inversion, ellipsis and emphasis are explained
      where they actually occur.
- [ ] Passage summary covers main idea, content, attitude and conclusion,
      within the length limits (中心思想 ≤ 40 字，其余 ≤ 30 字).
- [ ] Structure is grouped by function (提出问题 / 引出观点 / 实验 / 结论 …),
      covers every paragraph, and does not split a paragraph across blocks.
- [ ] Difficulties explain background, experiments, causation and implied views.

## Interaction

- [ ] Pure / phrase / syntax modes work.
- [ ] Translation toggle works, including turning it off.
- [ ] Panel Back, crumb navigation and Close work.
- [ ] Mobile drawer opens and closes; reading is not blocked.
- [ ] Article switcher works in a collection.
- [ ] Seven-choose-five blanked mode works.
- [ ] 查看答案 expands the whole answer block and each line shows letter + option text.
- [ ] Cloze, bank and grammar blanks open their question panel; restored mode
      inserts the right text only when answers are verified.
- [ ] Figures render from the single HTML file with no network request.
- [ ] Restored mode works only when reliable answers exist; answer words are
      clickable.
- [ ] Keyboard: Escape closes the panel; Alt+Left goes back; Alt+click a word
      skips the phrase.

## Offline and compatibility

- [ ] Open by double-click / `file://` with the network disabled.
- [ ] DevTools network panel shows no requests (or no network is available).
- [ ] Firefox 115 ESR tested, or explicitly recorded as not tested.
- [ ] Edge 109 / Chromium 109 tested, or explicitly recorded as not tested.
- [ ] Windows 7 tested, or explicitly recorded as not tested.
- [ ] No ES modules, `fetch`, optional chaining, external fonts, CDN or images.
- [ ] Page opens and scrolls on a low-memory machine; panel content is built on
      demand.
- [ ] iPhone Safari layout checked if a device/browser is available.

## Delivery report

State separately:

- what was validated automatically;
- what was clicked/tested in which browser and version;
- what could not be tested (Win7, Edge 109, real device, PDF pages);
- any content marked uncertain;
- any known limitation.

Never write "fully compatible with Windows 7" from a modern Chrome test.
