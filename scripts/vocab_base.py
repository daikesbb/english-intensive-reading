#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Seed a clean article vocabulary table from dict/dict_base.json.

Improvements in v4:
- Never crashes on possessives (`company's` / `company’s` -> maps to `company`).
- Strips option letters (`A.`/`B.`/`C.`/`D.`) when reading raw `.txt` files.
- Safe `-es`/`-s` lemmatization requiring `n.` or `v.` (prevents `notes -> not`,
  `themes -> them`, `others -> other(verb)`).
- Expanded irregular verb/noun/adjective table (`won`, `lit`, `laid`, `shelves`, etc.).
- Reading-frequency POS ordering (`pron.`, `art.`, `v.`, `n.`, ...; `abbr.` last).
- Auto-marks `context: true` ONLY on single-sense entries; multi-sense entries
  stay unmarked so `sense_sheet.py` disambiguates them explicitly.

Usage:
    python3 scripts/vocab_base.py work/src/article.txt -o work/vocab_base.json
    python3 scripts/vocab_base.py data/articles/a.json -o work/vocab_base.json
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys

SKILL_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_DICT = os.path.join(SKILL_DIR, "dict", "dict_base.json")

TOKEN_RE = re.compile(r"[A-Za-z]+(?:[-'’][A-Za-z]+)*")
# Strip leading option labels like "A. " or "21. " or "B." in raw .txt exam files
OPTION_LABEL_RE = re.compile(r"(?:^|(?<=\s))[A-G]\.(?=\s)")

POS_PRIORITY = {
    "pron.": 0, "art.": 1, "aux.": 2, "modal v.": 3, "conj.": 4,
    "prep.": 5, "v.": 6, "n.": 7, "adj.": 8, "adv.": 9, "num.": 10,
    "phr.": 11, "int.": 12, "abbr.": 99,
}

IRREGULAR = {
    # be / have / do / modals
    "am": ("be", "第一人称单数"), "is": ("be", "第三人称单数"), "are": ("be", "复数"),
    "was": ("be", "过去式"), "were": ("be", "过去式"), "been": ("be", "过去分词"),
    "being": ("be", "现在分词"),
    "has": ("have", "第三人称单数"), "had": ("have", "过去式/过去分词"),
    "does": ("do", "第三人称单数"), "did": ("do", "过去式"), "done": ("do", "过去分词"),
    # common irregular verbs
    "went": ("go", "过去式"), "gone": ("go", "过去分词"),
    "came": ("come", "过去式"), "saw": ("see", "过去式"), "seen": ("see", "过去分词"),
    "made": ("make", "过去式/过去分词"), "took": ("take", "过去式"), "taken": ("take", "过去分词"),
    "gave": ("give", "过去式"), "given": ("give", "过去分词"),
    "got": ("get", "过去式/过去分词"), "gotten": ("get", "过去分词"),
    "found": ("find", "过去式/过去分词"), "thought": ("think", "过去式/过去分词"),
    "told": ("tell", "过去式/过去分词"), "said": ("say", "过去式/过去分词"),
    "knew": ("know", "过去式"), "known": ("know", "过去分词"),
    "became": ("become", "过去式"), "began": ("begin", "过去式"), "begun": ("begin", "过去分词"),
    "brought": ("bring", "过去式/过去分词"), "bought": ("buy", "过去式/过去分词"),
    "built": ("build", "过去式/过去分词"), "caught": ("catch", "过去式/过去分词"),
    "chose": ("choose", "过去式"), "chosen": ("choose", "过去分词"),
    "dealt": ("deal", "过去式/过去分词"), "drew": ("draw", "过去式"), "drawn": ("draw", "过去分词"),
    "drove": ("drive", "过去式"), "driven": ("drive", "过去分词"),
    "ate": ("eat", "过去式"), "eaten": ("eat", "过去分词"),
    "fell": ("fall", "过去式"), "fallen": ("fall", "过去分词"),
    "fed": ("feed", "过去式/过去分词"), "felt": ("feel", "过去式/过去分词"),
    "fought": ("fight", "过去式/过去分词"), "flew": ("fly", "过去式"), "flown": ("fly", "过去分词"),
    "forgot": ("forget", "过去式"), "forgotten": ("forget", "过去分词"),
    "forgave": ("forgive", "过去式"), "forgiven": ("forgive", "过去分词"),
    "froze": ("freeze", "过去式"), "frozen": ("freeze", "过去分词"),
    "grew": ("grow", "过去式"), "grown": ("grow", "过去分词"),
    "heard": ("hear", "过去式/过去分词"), "held": ("hold", "过去式/过去分词"),
    "hid": ("hide", "过去式"), "hidden": ("hide", "过去分词"),
    "kept": ("keep", "过去式/过去分词"), "laid": ("lay", "过去式/过去分词"),
    "led": ("lead", "过去式/过去分词"), "left": ("leave", "过去式/过去分词"),
    "lent": ("lend", "过去式/过去分词"), "lit": ("light", "过去式/过去分词"),
    "lost": ("lose", "过去式/过去分词"), "meant": ("mean", "过去式/过去分词"),
    "met": ("meet", "过去式/过去分词"), "paid": ("pay", "过去式/过去分词"),
    "ran": ("run", "过去式"), "rang": ("ring", "过去式"), "rung": ("ring", "过去分词"),
    "rose": ("rise", "过去式"), "risen": ("rise", "过去分词"),
    "rode": ("ride", "过去式"), "ridden": ("ride", "过去分词"),
    "sent": ("send", "过去式/过去分词"), "shook": ("shake", "过去式"), "shaken": ("shake", "过去分词"),
    "shone": ("shine", "过去式/过去分词"), "shot": ("shoot", "过去式/过去分词"),
    "shown": ("show", "过去分词"), "sang": ("sing", "过去式"), "sung": ("sing", "过去分词"),
    "sank": ("sink", "过去式"), "sunk": ("sink", "过去分词"),
    "sat": ("sit", "过去式/过去分词"), "slept": ("sleep", "过去式/过去分词"),
    "sold": ("sell", "过去式/过去分词"), "spoke": ("speak", "过去式"), "spoken": ("speak", "过去分词"),
    "spent": ("spend", "过去式/过去分词"), "stood": ("stand", "过去式/过去分词"),
    "stole": ("steal", "过去式"), "stolen": ("steal", "过去分词"),
    "stuck": ("stick", "过去式/过去分词"), "struck": ("strike", "过去式/过去分词"),
    "swam": ("swim", "过去式"), "swum": ("swim", "过去分词"),
    "taught": ("teach", "过去式/过去分词"), "tore": ("tear", "过去式"), "torn": ("tear", "过去分词"),
    "threw": ("throw", "过去式"), "thrown": ("throw", "过去分词"),
    "understood": ("understand", "过去式/过去分词"),
    "woke": ("wake", "过去式"), "woken": ("wake", "过去分词"),
    "wore": ("wear", "过去式"), "worn": ("wear", "过去分词"),
    "won": ("win", "过去式/过去分词"), "wrote": ("write", "过去式"), "written": ("write", "过去分词"),
    "bore": ("bear", "过去式"), "borne": ("bear", "过去分词"),
    # irregular nouns
    "children": ("child", "复数"), "men": ("man", "复数"), "women": ("woman", "复数"),
    "feet": ("foot", "复数"), "teeth": ("tooth", "复数"), "mice": ("mouse", "复数"),
    "shelves": ("shelf", "复数"), "leaves": ("leaf", "复数"), "halves": ("half", "复数"),
    "knives": ("knife", "复数"), "wives": ("wife", "复数"), "wolves": ("wolf", "复数"),
    "thieves": ("thief", "复数"), "lives": ("life", "复数"),
    # irregular comparatives / superlatives
    "better": ("good", "比较级"), "best": ("good", "最高级"),
    "worse": ("bad", "比较级"), "worst": ("bad", "最高级"),
    "less": ("little", "比较级"), "least": ("little", "最高级"),
    "further": ("far", "比较级"), "furthest": ("far", "最高级"),
    "farther": ("far", "比较级"), "farthest": ("far", "最高级"),
    "easiest": ("easy", "最高级"), "easier": ("easy", "比较级"),
}


def load_dict(path):
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)


def collect_texts(obj):
    if isinstance(obj, list):
        for item in obj:
            yield from collect_texts(item)
        return
    if not isinstance(obj, dict):
        return
    for key in ("paragraphs", "sentences"):
        for item in obj.get(key) or []:
            if isinstance(item, dict) and isinstance(item.get("text"), str):
                yield item["text"]
    for key in ("questions", "items"):
        for item in obj.get(key) or []:
            if not isinstance(item, dict):
                continue
            if isinstance(item.get("stem"), str):
                yield item["stem"]
            for opt in item.get("options") or []:
                text = opt.get("text") if isinstance(opt, dict) else opt
                if isinstance(text, str):
                    yield text
    for gap_key in ("sevenChooseFive", "gaps"):
        scf = obj.get(gap_key) or {}
        for opt in scf.get("options") or []:
            text = opt.get("text") if isinstance(opt, dict) else opt
            if isinstance(text, str):
                yield text
    for table in obj.get("tables") or []:
        for row in table.get("rows") or []:
            for cell in row if isinstance(row, list) else [row]:
                if isinstance(cell, str):
                    yield cell
    for art in obj.get("articles") or []:
        yield from collect_texts(art)


def read_tokens(path):
    if path == "-":
        raw = OPTION_LABEL_RE.sub("", sys.stdin.read())
        yield from TOKEN_RE.findall(raw)
        return
    with open(path, "r", encoding="utf-8-sig") as fh:
        text = fh.read()
    if path.lower().endswith(".json"):
        data = json.loads(text)
        for chunk in collect_texts(data):
            yield from TOKEN_RE.findall(chunk)
    else:
        cleaned = OPTION_LABEL_RE.sub("", text)
        yield from TOKEN_RE.findall(cleaned)


def has_pos(entry, *poses):
    ep = entry.get("pos") or {}
    return any(p in ep for p in poses)


def lookup_form(surface, dictionary):
    """Always return a 2-tuple: (lemma, inflection_label) or (None, None)."""
    s = surface.lower().replace("\u2019", "'")
    if s in dictionary:
        return s, None
    if s in IRREGULAR:
        lemma, label = IRREGULAR[s]
        return (lemma, label) if lemma in dictionary else (None, None)

    def first_hit(cands, label, require_poses=None):
        for c in cands:
            if c and c in dictionary:
                if require_poses is None or has_pos(dictionary[c], *require_poses):
                    return c, label
        return None

    # Possessives: company's -> company (never crash, never create fake lemma)
    if s.endswith("'s") and len(s) > 2:
        base = s[:-2]
        if base in dictionary:
            return base, "所有格"
        return None, None

    if s.endswith("n't"):
        hit = first_hit([s[:-3], s[:-2]], "缩写")
        if hit:
            return hit

    # -ies -> -y (only for nouns / verbs)
    if s.endswith("ies") and len(s) > 3:
        hit = first_hit([s[:-3] + "y"], None, require_poses=("n.", "v."))
        if hit:
            label = "复数" if has_pos(dictionary[hit[0]], "n.") else "第三人称单数"
            return hit[0], label

    # -es: check s[:-1] first unless s[:-2] ends with s/x/z/ch/sh/o
    if s.endswith("es") and len(s) > 3:
        stem2 = s[:-2]
        stem1 = s[:-1]
        if stem2.endswith(("s", "x", "z", "ch", "sh", "o")):
            cands = [stem2, stem1]
        else:
            cands = [stem1, stem2]
        hit = first_hit(cands, None, require_poses=("n.", "v."))
        if hit:
            label = "复数" if has_pos(dictionary[hit[0]], "n.") else "第三人称单数"
            return hit[0], label

    # -s (only for nouns / verbs, skip -ss)
    if s.endswith("s") and not s.endswith("ss") and len(s) > 2:
        hit = first_hit([s[:-1]], None, require_poses=("n.", "v."))
        if hit:
            label = "复数" if has_pos(dictionary[hit[0]], "n.") else "第三人称单数"
            return hit[0], label

    # -ied / -ed
    if s.endswith("ied") and len(s) > 3:
        hit = first_hit([s[:-3] + "y"], "过去式", require_poses=("v.",))
        if hit:
            return hit
    if s.endswith("ed") and len(s) > 3:
        base = s[:-2]
        cands = [base, base + "e"]
        if len(base) > 2 and base[-1] == base[-2]:
            cands.insert(1, base[:-1])
        hit = first_hit(cands, "过去式", require_poses=("v.",))
        if hit:
            return hit

    # -ing
    if s.endswith("ing") and len(s) > 4:
        base = s[:-3]
        cands = [base, base + "e"]
        if len(base) > 2 and base[-1] == base[-2]:
            cands.insert(1, base[:-1])
        hit = first_hit(cands, "现在分词", require_poses=("v.",))
        if hit:
            return hit

    # -iest / -ier / -est / -er
    if s.endswith("iest") and len(s) > 4:
        hit = first_hit([s[:-4] + "y"], "最高级", require_poses=("adj.", "adv."))
        if hit:
            return hit
    if s.endswith("ier") and len(s) > 3:
        hit = first_hit([s[:-3] + "y"], "比较级", require_poses=("adj.", "adv."))
        if hit:
            return hit
    if (s.endswith("est") and len(s) > 4) or (s.endswith("er") and len(s) > 3):
        cut = 3 if s.endswith("est") else 2
        base = s[:-cut]
        cands = [base, base + "e"]
        if len(base) > 2 and base[-1] == base[-2]:
            cands.insert(1, base[:-1])
        hit = first_hit(cands, "最高级" if cut == 3 else "比较级",
                        require_poses=("adj.", "adv."))
        if hit:
            return hit

    return None, None


def ipa(entry):
    raw = (entry.get("ukphone") or entry.get("usphone") or "").strip()
    if not raw:
        return ""
    return "/" + raw.strip("/") + "/"


SENSE_LIMIT = 4


def build_entry(lemma, entry):
    pos_out = []
    short = {"n.": "n", "v.": "v", "adj.": "adj", "adv.": "adv", "prep.": "prep",
             "conj.": "conj", "pron.": "pron", "num.": "num", "art.": "art",
             "int.": "int", "aux.": "aux", "modal v.": "modal", "phr.": "phr",
             "abbr.": "abbr"}
    raw_pos = list((entry.get("pos") or {}).items())
    raw_pos.sort(key=lambda kv: (POS_PRIORITY.get(kv[0], 50), kv[0]))
    for pos, senses in raw_pos:
        chosen = senses[:SENSE_LIMIT]
        if not chosen:
            continue
        tag = short.get(pos, "x")
        pos_out.append({
            "pos": pos,
            "senses": [
                {"id": "{0}-{1}-{2}".format(lemma, tag, i + 1), "zh": zh}
                for i, zh in enumerate(chosen)
            ],
        })
    # Auto-mark context ONLY when there is strictly 1 sense in total
    total = sum(len(p["senses"]) for p in pos_out)
    if total == 1:
        pos_out[0]["senses"][0]["context"] = True
    return {
        "lemma": lemma,
        "ipa": ipa(entry),
        "pos": pos_out,
        "inflections": [],
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("source", help="article JSON, plain text file, or - for stdin")
    ap.add_argument("-o", "--out", help="write the vocab object here (default stdout)")
    ap.add_argument("--dict", default=DEFAULT_DICT, help="dict_base.json path")
    ap.add_argument("--min-len", type=int, default=1, help="skip tokens shorter than this")
    args = ap.parse_args()

    dictionary = load_dict(args.dict)
    vocab = {}
    surface_count = 0
    missing = []

    for token in read_tokens(args.source):
        token = token.strip("'\u2019-")
        if len(token) < args.min_len:
            continue
        surface_count += 1
        lemma, label = lookup_form(token, dictionary)
        if not lemma:
            low = token.lower().replace("\u2019", "'")
            if low not in missing:
                missing.append(low)
            continue
        if lemma not in vocab:
            vocab[lemma] = build_entry(lemma, dictionary[lemma])
        if label:
            forms = vocab[lemma]["inflections"]
            form = token.lower().replace("\u2019", "'")
            if form not in {f["form"] for f in forms}:
                forms.append({"form": form, "label": label})

    for lem in list(vocab.keys()):
        vocab[lem]["pos"] = [p for p in vocab[lem]["pos"] if p["senses"]]
        if not vocab[lem]["pos"]:
            del vocab[lem]

    payload = json.dumps(vocab, ensure_ascii=False, indent=2)
    if args.out:
        out_dir = os.path.dirname(os.path.abspath(args.out))
        if out_dir:
            os.makedirs(out_dir, exist_ok=True)
        with open(args.out, "w", encoding="utf-8") as fh:
            fh.write(payload)
        print("词元 {0} 个，唯一词条 {1} 个，未收录 {2} 个".format(
            surface_count, len(vocab), len(missing)), file=sys.stderr)
        if missing:
            print("未收录（需手写）：" + ", ".join(missing), file=sys.stderr)
        print("底表已写入 " + args.out, file=sys.stderr)
    else:
        print(payload)


if __name__ == "__main__":
    main()
