# Data schema

The build accepts one article object or `{"articles": [ ... ]}`. The runtime
format is produced by `scripts/reader_data.py`; authors write the source format.

## Article

| Field | Required | Meaning |
| --- | --- | --- |
| `schemaVersion` | yes | `3` (current), `2` (strict option rules) or `1` (legacy). See below |
| `id` | yes | stable kebab-case id, unique in a collection |
| `title` | yes | display title |
| `subtitle` | no | paper / section subtitle |
| `author` | no | author or empty |
| `date` | no | date string |
| `level` | yes | e.g. `高三 / 四六级` |
| `kind` | no | `reading` (default), `seven-choose-five`, `cloze`, `bank`, `grammar` |
| `articleLabel` | no | `A`, `B`, `C`, `D`, or the Chinese section name |
| `paper` | no | paper name |
| `source` | yes | `{name, url?, license, note?}` |
| `intro` | no | Chinese reading note |
| `paragraphs` | yes | body paragraphs |
| `tables` | no | tables anchored after a paragraph |
| `figures` | no | inlined images anchored after a paragraph |
| `sentences` | yes | full sentence analyses |
| `vocab` | yes | vocabulary entries |
| `senseOverrides` | no | per-occurrence sense choices |
| `phrases` | yes | phrase entries and occurrences |
| `questions` | no | printed questions / cloze / grammar items |
| `passage` | yes | summary, structure, difficulties |
| `sevenChooseFive` | no | gaps and A–G options (legacy name, seven-choose-five) |
| `gaps` | no | gaps and A–G options for `bank` |

## schemaVersion 3

Version 3 is the current authoring format. Compared with 2 it:

- drops the per-question analysis fields (`why`, `reasons`, `quote`); an answer
  only needs `answer` + `answerSource`, and the reader shows one answer block
  under the question group as `21. A（option text）`;
- makes `en` / `enZh` optional on senses and phrases: the contextual sense may
  carry one example, common senses and related expressions are plain glosses;
- requires `stemTranslation` on reading questions, and every stem/option word and
  phrase to resolve to vocabulary so it is clickable like body text;
- keeps `answer: null` + `answerNote` when the paper prints no key.

Versions 1 and 2 still build: `quote` is only checked when present, and their
extra analysis fields are simply not rendered.

## Kinds

| `kind` | Gaps live in | Options | Restored text |
| --- | --- | --- | --- |
| `reading` | none | per question | — |
| `seven-choose-five` | `sevenChooseFive` | shared A–G | option text + letter |
| `bank` | `gaps` | shared (A–G, any count ≥2) | option text + letter |
| `cloze` | derived from `questions` | per question A–D | chosen option text |
| `grammar` | derived from `questions` | none | answer word |

## Paragraph

```json
{"id":"p1","text":"Exact printed text.","kind":"body"}
```

`kind` is `body` (default) or `heading`. Every non-whitespace character in a body
paragraph must be covered by sentence objects in order. Gap markers `[[36]]` may
sit between sentences or inside one; for `cloze` and `grammar` the markers must
equal the question numbers, and for `grammar` the printed prompt must follow the
marker as `(word)` — the same word as the question's `hint`.

## Sentence

```json
{
  "id":"s1",
  "paragraphId":"p1",
  "text":"Exact sentence.",
  "translation":"准确、自然的中文翻译。",
  "literal":"必要时给出直译；否则空字符串。",
  "skeleton":"subject + verb + object",
  "components":[
    {"role":"主语","parts":["The subject"],"type":"subject","note":"说明"}
  ],
  "grammar":[{"title":"定语从句","explain":"..."}],
  "tips":["易错点 / 理解提示"]
}
```

`parts` are exact quoted substrings of the sentence. They must not cut through a
word. Component `type` controls colour: `subject`, `predicate`, `object`,
`adverbial`, `attribute`, `clause`, `other`.

`layers` is deprecated: the reader no longer renders it. `tips` is optional and
should only carry a real misreading risk; a simple sentence can omit it.

## Vocabulary

```json
"score": {
  "lemma":"score",
  "ipa":"/skɔː(r)/",
  "inflections":[{"form":"scores","label":"复数"}],
  "pos":[
    {"pos":"n.","senses":[
      {"id":"score-n-1","zh":"得分"},
      {"id":"score-n-2","zh":"二十","context":true,
       "special":"熟词生义","contrast":"常见义是分数；此处是旧式数量单位。",
       "en":"Four score and seven years ago.","enZh":"八十七年前。"}
    ]}
  ],
  "collocations":[{"text":"keep score","zh":"记分","en":"...","enZh":"..."}],
  "synonyms":[{"text":"grade","zh":"分数","diff":"..."}],
  "confusables":[{"text":"score / point","diff":"...","en":"...","enZh":"..."}],
  "note":"..."
}
```

- Every sense needs `id` and `zh`. `en` / `enZh` are optional and must come
  together; when present the reader hides them until the sense is clicked.
- Seed the table with `python3 scripts/vocab_base.py <article> -o work/vocab_base.json`,
  which reads `dict/dict_base.json` and fills lemma, IPA, pos, candidate senses and
  inflections. Then edit it in two passes: pass 1 sets the contextual sense and
  trims every entry to its tier; pass 2 touches only the 15–20 focus words.
- A seeded row is not finished copy: leaving the generic first sense, the full
  dictionary list or an untouched inflection label is a defect. Write the final
  glosses, collocations and examples yourself as a high-school / CET-4 teacher.
  Never keep `[计]`/`[化]`-style tags, detached “人名”, or mechanical lemmas
  (`Pershing → persh`, `number → numb`, `can → 装罐`).
- Analyse the contextual sense with `context: true`; it renders first and may
  carry one short example. Other senses render under 常用义项 as one-line
  glosses, ordered by frequency, with no example.

Vocabulary tiers (grade first, then write):

| Tier | Scope | Required |
| --- | --- | --- |
| 1 | articles, prepositions, conjunctions, pronouns, auxiliaries, modal verbs, names/places/brands | `pos`, `ipa`, one contextual `zh`; no collocations, no extra senses, no synonym rows |
| 2 | common nouns, adjectives, adverbs, verbs in their familiar sense | context sense + 1–2 high-frequency common senses; rare technical senses dropped |
| 3 | 15–20 focus words: core verbs, exam points, 熟词生义 | context sense + 2–3 common senses; 6–10 `collocations` for high-frequency verbs; `special` + `contrast` when the sense differs from the first reflex; `synonyms`/`confusables` only when genuinely confusable |

- Tier 1 examples: `can` → `modal v. 能；可以`; `a` → `art. 一（个）`;
  `Pershing` → `n. 潘兴（人名）`. Keep proper nouns as printed; do not force a
  lemma.
- `collocations` are 6–10 items for **focus** high-frequency verbs, `text` +
  `zh`, meanings only. Add `en`/`enZh` only when it genuinely helps.
- Use `senseOverrides` when different occurrences need different senses.
- `forms` are resolved from `inflections`; an inflected form may not also be a
  separate vocabulary key.
- `inflections[].label` must match the main `pos`: nouns use `复数`, never
  “第三人称单数”; verbs use `第三人称单数`/`第三人称单数现在时`, never “复数”.

## Sense override

```json
{"sentenceId":"s4","surface":"that","nth":2,"sense":"that-det-1"}
```

`nth` is 1-based among the same surface in that sentence.

## Phrase

```json
"give-ones-life": {
  "display":"gave their lives",
  "kind":"collocation",
  "meaning":"献出生命",
  "contextMeaning":"为……献出生命",
  "structure":"give one's life",
  "usage":"庄重语域",
  "examples":[{"en":"They gave their lives for freedom.","zh":"他们为自由献出生命。"}],
  "occurrences":[{"sentenceId":"s4","parts":["gave their lives"]}],
  "extensions":[{"text":"lose one's life","zh":"丧生"},{"text":"risk one's life","zh":"冒生命危险"}],
  "notes":"..."
}
```

`kind` is `phrasal-verb`, `collocation`, `pattern`, `rhetoric`, `discourse` or
`idiom`. Non-contiguous phrases use multiple `parts`; the reader highlights all
parts and opens one analysis. Parts must not split words.

Every phrase must provide **1–2 bilingual examples** (`en` + `zh`) at
high-school / CET-4 difficulty. An empty `examples` array is a defect.

`extensions` renders as 同类搭配: related expressions of the same head word,
**meanings only**, no example sentences. Use it when the phrase's head is a
high-frequency verb (`put`, `take`, `hold`, `make`, `get`). `structure` and
`usage` are optional in v3.

## Questions

```json
{"number":21,"stem":"Where did the cat sit?","stemTranslation":"猫坐在哪里？",
 "options":[{"id":"A","text":"On the mat.","translation":"在垫子上。"}],
 "answer":null,"answerNote":"原卷未附标准答案，待核实"}
```

`stemTranslation` is the whole-sentence Chinese translation of the stem and is
required for reading questions in v3. The stem and every option are clickable
word by word, so their words and phrases must resolve to vocabulary. Mark stem
phrases in `stemPhrases` with the same shape as option `phrases`.

Options must be A, B, C, D in order. If `answer` is present it must match an
option id. If `answer` is null, `answerNote` is required.

An answer needs only its letter and its source:

```json
{"number":21,"stem":"...","options":[...],"answer":"B","answerSource":"原卷答案页 P8"}
```

| field | required when | meaning |
| --- | --- | --- |
| `answerSource` | answer set | where the key comes from (page, teacher, key sheet) |
| `why` / `reasons` / `quote` | legacy only | v1/v2 analysis; not rendered any more |

The reader prints all answers in one block under the question group, as
`21. B（They make a difference to mood.）`, so the option text always travels with
the letter. A question with `answer: null` must not carry `why`, `quote` or
`reasons`; it shows `answerNote` instead.

Every option should carry a Chinese `translation` and is clickable word by word,
so every option word needs a vocabulary entry. With `schemaVersion: 2` both are
hard errors; v1 papers only warn.

```json
{"id":"B","text":"They make a difference to mood.","translation":"它们会改善情绪。",
 "phrases":[{"display":"make a difference","parts":["make a difference"],
             "kind":"collocation","meaning":"起作用；带来改变",
             "examples":[{"en":"A short walk can make a difference.","zh":"短距离散步也能带来改变。"}]}]}
```

Option `phrases` are anchored inside that option's text only; `occurrences` and
sentence links are not used. They open the same phrase panel as body phrases.

## Passage

```json
"passage":{
  "summary":{"mainIdea":"…","coreContent":"…","attitude":"…","conclusion":"…"},
  "structure":[
    {"title":"引出问题","paragraphs":["p1"],"summary":"一句话作用。"},
    {"title":"提出建议","paragraphs":["p2","p3"],"summary":"一句话作用。"}
  ],
  "difficulties":[{"title":"…","body":"…","paragraphId":"p2"}]
}
```

Summary is a hint: 中心思想 ≤ 40 字，其余三项 ≤ 30 字（校验超过 60/45 字会告警）。
Structure is grouped by function and must cover every paragraph exactly once;
the legacy one-item-per-paragraph shape (`paragraphId`, `label`, `role`,
`logic`) is still accepted. A function block may span paragraphs but never splits
one.

## Tables

```json
{"afterParagraph":"p3","headers":["Arrangements","Date"],
 "rows":[["Registration deadline","31 March 2027"]]}
```

Table text is not tokenized; keep it exact. Table cells are valid evidence for
`quote`.

## Seven-choose-five

Paragraphs contain `[[36]]` … `[[40]]`.

```json
"sevenChooseFive":{
  "answersAvailable":false,
  "answerSource":"",
  "blanks":[{"number":36,"answer":null}],
  "options":[{"id":"A","text":"...","translation":"..."}]
}
```

If `answersAvailable` is true, every blank needs a valid answer letter and the
letters must be unique (one option per gap). `answerSource` is required on the
block; per-blank `why` is legacy and no longer rendered. The restored mode then
becomes available. Restored answer words must resolve to vocabulary entries; the
build validates them. If answers are absent, no blank may carry `answer`, `why`
or `quote`, restored mode is disabled and the reader says why.

## Cloze

`kind: "cloze"`, body markers `[[21]]` … matching the question numbers. Each
question owns its options:

```json
{"number":21,"stem":"第 21 空","options":[{"id":"A","text":"day","translation":"一天"}],
 "answer":"B","answerSource":"答案页 P8"}
```

Restored mode inserts the chosen option's text at the gap; the blank opens its
question panel with the stem, options, translations and the answer. The answer
block lists it as `21. B（day）`.

## Sentence bank

`kind: "bank"` with a shared `gaps` block; questions, if present, carry only the
number. The block is the same shape as `sevenChooseFive`:

```json
"gaps":{"answerSource":"答案页 P9",
        "blanks":[{"number":1,"answer":"A"}],
        "options":[{"id":"A","text":"...","translation":"..."}]}
```

Letters must be unique across gaps.

## Grammar fill

`kind: "grammar"`. The printed prompt stays in the paragraph right after the gap:

```json
"paragraphs":[{"id":"p1","text":"A child [[56]] (develop) quickly."}]
"questions":[{"number":56,"hint":"develop","answer":"develops",
              "answerZh":"发育（第三人称单数）","answerSource":"答案页 P9"}]
```

`hint` must equal the word inside the printed brackets; the build marks that
bracket in the reader. No options and no `reasons` are expected. The answer block
prints `56. develops（发育）`.

## Figures

```json
"figures":[{"afterParagraph":"p3","file":"img/map-a.png",
            "alt":"地图：博物馆在车站东侧","caption":"图 1"}]
```

`file` is relative to the JSON file's folder (no `..`, no absolute path), PNG or
JPEG only. The build inlines it as a data URI, so the finished HTML stays a
single offline file. `alt` is required and is also evidence-checkable text.

## Runtime additions

The builder adds:

- `tokens` (article words), `optionTokens` (restored answer words);
- `occurrences` (phrase instances with parts and token indices);
- `segments` (render map with word/phrase ids);
- `wordCount`, `sentenceCount` (article words only).

Do not hand-author these fields.

## Compile errors are content errors

If validation says a quote is missing or a phrase splits a word, fix the source
quote. Do not loosen the validator.
