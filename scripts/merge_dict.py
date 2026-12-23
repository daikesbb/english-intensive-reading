#!/usr/bin/env python3
"""Merge the seven Youdao word lists in dict/ into one compact dictionary.

Input : dict/{ChuZhong_2,GaoZhong_2,GaoZhong_3,CET4_2,CET4_3,CET6_2,CET6_3}.json
        Each file is JSONL (one entry object per line); a whole-file JSON array
        or single object is also accepted.
Output: dict/dict_base.json  ->  {word: {word, ukphone, usphone, pos, examples}}

Only lookup data is kept (IPA + part-of-speech grouped Chinese senses + 1-2
short bilingual examples).  Exam banks, book ids, ranks, speech URLs and other
bulk fields are dropped, which is what makes the merge worth doing.

Usage: python3 scripts/merge_dict.py [--dict-dir PATH] [--out PATH]
"""

import argparse
import json
import os
import re
import sys
import unicodedata

SKILL_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_DICT_DIR = os.path.join(SKILL_DIR, "dict")

# Merge priority: earlier books win for spelling / IPA; later books only add
# senses and examples the earlier ones do not have.
BOOK_ORDER = [
    "GaoZhong_2",
    "CET4_2",
    "CET6_2",
    "ChuZhong_2",
    "GaoZhong_3",
    "CET4_3",
    "CET6_3",
]

# ---------------------------------------------------------------- text utils

ACCENTS = {
    "à": "a", "á": "a", "â": "a", "ã": "a", "ä": "a", "å": "a", "ā": "a",
    "è": "e", "é": "e", "ê": "e", "ë": "e", "ē": "e",
    "ì": "i", "í": "i", "î": "i", "ï": "i", "ī": "i",
    "ò": "o", "ó": "o", "ô": "o", "ö": "o", "õ": "o", "ō": "o", "ø": "o",
    "ù": "u", "ú": "u", "û": "u", "ü": "u", "ū": "u",
    "ý": "y", "ÿ": "y",
    "ç": "c", "ñ": "n",
    "æ": "ae", "œ": "oe",
    "ß": "ss",
}


def strip_accents(text):
    """Fold Latin-1/2 accented letters to plain English letters (keep IPA)."""
    if not text:
        return text
    text = text.replace("\u2019", "'")
    out = []
    for ch in text:
        low = ch.lower()
        if low in ACCENTS:
            rep = ACCENTS[low]
            out.append(rep.upper() if ch.isupper() and len(rep) == 1 else rep)
        else:
            # Any other accented letter: drop the combining mark if it has one.
            dec = unicodedata.normalize("NFD", ch)
            base = "".join(c for c in dec if not unicodedata.combining(c))
            out.append(base if base else ch)
    return "".join(out)


# Tags left over from dictionary data: [计] [化] [医] [电] [经] 人名 地名 ...
# Domain tags such as [计] [化] [医] [经管] [网络]; never touches "（计划等）" notes.
TAG_RE = re.compile(r"[\[【][\u4e00-\u9fff]{1,8}[\]】]")
# "(Able)人名" / "（地名）" / bare "人名：" leftovers.
NAME_RE = re.compile(r"[（(][^）)]{0,30}[）)]\s*(?:人名|地名|姓氏)|(?:人名|地名|姓氏)\s*[:：]?")
LABEL_RE = re.compile(r"^\s*(?:人名|地名|姓氏|商标|缩略语?|网络用语|俚语)\s*[:：]?\s*")
# "(伊朗)阿布勒" / "（英）埃布尔": a place tag plus a pure transliteration.
NAME_TRANSLIT_RE = re.compile(r"^[（(][^）)]{1,12}[）)]\s*[\u4e00-\u9fff]{2,6}$")
# Leading dialect labels, not grammar notes.
REGION_RE = re.compile(r"^[（(]\s*(?:英|美|澳|加|新西兰|爱尔兰)\s*[）)]\s*")
SPACE_RE = re.compile(r"\s+")


def sense_key(sense):
    """Comparison key: ignore spacing and 销/消 spelling variants (撤销/撤消)."""
    return sense.replace(" ", "").replace("销", "消")


def clean_sense(text):
    """Remove dictionary residue, normalise spacing and punctuation."""
    if not text:
        return ""
    text = strip_accents(text)
    text = TAG_RE.sub("", text)
    text = NAME_RE.sub("", text)
    text = LABEL_RE.sub("", text)
    text = REGION_RE.sub("", text)  # "(英)数学" -> "数学"; "(使)变紧" untouched
    text = text.replace("〈", "").replace("〉", "")
    text = SPACE_RE.sub(" ", text).strip(" ;；,，.。、")
    return text


def split_senses(text):
    """Split a tranCn gloss on top-level punctuation into single senses.

    `；;，,、` all separate glosses in these files; brackets are respected so
    "（使）担心，忧虑" stays two sensible pieces while "（英，口）" does not split.
    """
    parts, buf, depth = [], [], 0
    for ch in text:
        if ch in "（(【[":
            depth += 1
        elif ch in "）)】]":
            depth = max(0, depth - 1)
        if ch in "；;，,、" and depth == 0:
            parts.append("".join(buf))
            buf = []
        else:
            buf.append(ch)
    parts.append("".join(buf))
    return parts


POS_MAP = {
    "n": "n.", "noun": "n.",
    # vt./vi. are merged into one v. bucket: the glosses are the same teacher
    # copy and the split only produced duplicates in the reader.
    "v": "v.", "verb": "v.", "vt": "v.", "vi": "v.",
    "transitive": "v.", "intransitive": "v.",
    "adj": "adj.", "a": "adj.", "adjective": "adj.",
    "adv": "adv.", "ad": "adv.", "adverb": "adv.",
    "prep": "prep.", "preposition": "prep.",
    "conj": "conj.", "conjunction": "conj.",
    "pron": "pron.", "pronoun": "pron.",
    "num": "num.", "numeral": "num.",
    "art": "art.", "article": "art.",
    "int": "int.", "interj": "int.", "interjection": "int.",
    "aux": "aux.", "modal": "modal v.", "modal v": "modal v.",
    "abbr": "abbr.", "phrase": "phr.", "phr": "phr.",
}
POS_ORDER = ["n.", "v.", "aux.", "modal v.", "adj.", "adv.",
             "prep.", "conj.", "pron.", "num.", "art.", "int.", "phr.", "abbr."]


POS_SPLIT_RE = re.compile(r"\s*(?:&|/|、|＋|\+|和|及)\s*")
POS_PREFIX_RE = re.compile(r"^[（(][^）)]*[）)]\s*")


def norm_pos(pos):
    """Normalise `pos` to a list: "vt&vi&n" -> ["vt.", "vi.", "n."]."""
    raw = (pos or "").strip().lower()
    raw = POS_PREFIX_RE.sub("", raw)          # e.g. "(缩作OK)a&ad"
    out = []
    for piece in POS_SPLIT_RE.split(raw):
        piece = piece.strip().strip(".").strip()
        if not piece:
            continue
        mapped = POS_MAP.get(piece, (piece + ".") if piece else "")
        if mapped and mapped not in out:
            out.append(mapped)
    return out or ["其他"]


# ------------------------------------------------------------ input readers


def load_json_text(path):
    with open(path, "r", encoding="utf-8-sig") as fh:
        return fh.read()


def iter_entries(path):
    """Yield entry dicts from JSONL, a JSON array or a single JSON object."""
    text = load_json_text(path).strip()
    if not text:
        return
    # 1) Whole file is valid JSON (array / object / single entry).
    try:
        data = json.loads(text)
    except ValueError:
        data = None
    if data is not None:
        if isinstance(data, list):
            for item in data:
                if isinstance(item, dict):
                    yield item
            return
        if isinstance(data, dict):
            if "headWord" in data:
                yield data
                return
            # Maybe {word: entry} mapping.
            for key, item in data.items():
                if isinstance(item, dict):
                    item.setdefault("headWord", key)
                    yield item
            return
    # 2) JSONL, one object per line (also survives a few broken lines).
    good = bad = 0
    for line in text.splitlines():
        line = line.strip().rstrip(",")
        if not line:
            continue
        try:
            item = json.loads(line)
        except ValueError:
            bad += 1
            continue
        if isinstance(item, dict):
            good += 1
            yield item
    if bad:
        print("  ! {0} 行无法解析，已跳过".format(bad), file=sys.stderr)


# ------------------------------------------------------------ entry reading


def word_content(entry):
    """Return the innermost content dict holding trans / phone / sentences."""
    content = entry.get("content")
    if not isinstance(content, dict):
        return {}
    inner = content.get("word")
    if isinstance(inner, dict) and isinstance(inner.get("content"), dict):
        return inner["content"]
    if isinstance(content.get("trans"), list) or "usphone" in content:
        return content
    return {}


def iter_senses(c):
    for trans in c.get("trans") or []:
        if not isinstance(trans, dict):
            continue
        raw = trans.get("tranCn") or ""
        pieces = split_senses(strip_accents(raw))
        poses = norm_pos(trans.get("pos"))
        # A name row is "(Able)人名；(伊朗)阿布勒": its plain transliterations are
        # noise, but a row that merely mentions 人名 in a usage note (saint) is
        # not a name row and keeps its real senses.
        name_row = any(re.search(r"人名|地名|姓氏", p) for p in pieces)
        for piece in pieces:
            if re.search(r"人名|地名|姓氏", piece):
                continue
            if name_row and NAME_TRANSLIT_RE.match(piece.strip()):
                continue
            sense = clean_sense(piece)
            if sense:
                for pos in poses:
                    yield pos, sense


def iter_examples(c, limit=6):
    """Short bilingual examples only, newest book order does not matter."""
    sentences = (c.get("sentence") or {}).get("sentences") or []
    picked = 0
    for s in sentences:
        if not isinstance(s, dict):
            continue
        en = (s.get("sContent") or "").strip()
        zh = (s.get("sCn") or "").strip()
        if not en or not zh:
            continue
        if len(en) > 110 or len(zh) > 80:
            continue
        if en.endswith("?") or "___" in en or "(=" in en or "（=" in en:
            continue
        yield {"en": en, "zh": zh}
        picked += 1
        if picked >= limit:
            return


# ------------------------------------------------------------------ merging


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--dict-dir", default=DEFAULT_DICT_DIR)
    ap.add_argument("--out", default=None)
    args = ap.parse_args()

    dict_dir = os.path.abspath(args.dict_dir)
    out_path = args.out or os.path.join(dict_dir, "dict_base.json")

    merged = {}       # key -> record
    seen_sense = {}   # key -> {pos: set(clean sense)}
    seen_example = {}  # key -> set(en.lower())
    missing = []

    for book in BOOK_ORDER:
        path = os.path.join(dict_dir, book + ".json")
        if not os.path.exists(path):
            missing.append(book)
            continue
        n_book = n_new = 0
        for entry in iter_entries(path):
            head = strip_accents(str(entry.get("headWord") or "")).strip()
            if not head:
                continue
            key = head.lower()
            c = word_content(entry)
            rec = merged.get(key)
            if rec is None:
                rec = merged[key] = {
                    "word": head,
                    "ukphone": "",
                    "usphone": "",
                    "pos": {},
                    "examples": [],
                }
                seen_sense[key] = {}
                seen_example[key] = set()
                n_new += 1
            else:
                # Prefer a spelling that carries no stray punctuation.
                if len(head) > len(rec["word"]) and head.isalpha():
                    rec["word"] = head
            n_book += 1

            for field in ("ukphone", "usphone"):
                # Never fold accents here: IPA needs æ, ø, ɜ and friends.
                val = SPACE_RE.sub(" ", str(c.get(field) or "")).strip()
                if val and not rec[field]:
                    rec[field] = val

            senses = seen_sense[key]
            for pos, sense in iter_senses(c):
                bucket = senses.setdefault(pos, {})  # dict keeps insertion order
                skey = sense_key(sense)
                if any(skey == sense_key(old) for old in bucket):
                    continue
                # Drop a sense that is merely part of a longer existing one.
                if any(skey in sense_key(old) for old in bucket):
                    continue
                for old in [o for o in bucket if sense_key(o) in skey]:
                    del bucket[old]
                bucket[sense] = None

            ex_seen = seen_example[key]
            for ex in iter_examples(c):
                sig = ex["en"].lower()
                if sig in ex_seen:
                    continue
                if len(rec["examples"]) >= 2:
                    break
                ex_seen.add(sig)
                rec["examples"].append(ex)

        print("  {0:12} 读入 {1:5} 条，新增词 {2:4}".format(book, n_book, n_new))

    if missing:
        print("  ! 缺少文件: " + ", ".join(missing), file=sys.stderr)
    if not merged:
        print("没有读到任何词书，已停止，未改动 {0}".format(out_path), file=sys.stderr)
        return 1

    # Finalise: order pos keys, cap senses, drop entries with no gloss at all.
    final = {}
    for key in sorted(merged):
        rec = merged[key]
        pos_map = {}
        for pos in POS_ORDER + ["其他"]:
            bucket = seen_sense[key].get(pos)
            if not bucket:
                continue
            # Keep source (frequency) order; buckets are insertion-ordered sets.
            pos_map[pos] = list(bucket)[:8]
        if not pos_map:
            continue
        rec["pos"] = pos_map
        final[key] = rec

    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    tmp = out_path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(final, fh, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
    os.replace(tmp, out_path)

    size_mb = os.path.getsize(out_path) / 1024 / 1024
    with_ipa = sum(1 for r in final.values() if r["ukphone"] or r["usphone"])
    with_ex = sum(1 for r in final.values() if r["examples"])
    print("\n合并完成 -> {0}".format(out_path))
    print("总词条数: {0}".format(len(final)))
    print("文件大小: {0:.2f} MB".format(size_mb))
    print("带音标: {0} ({1:.1f}%)".format(with_ipa, with_ipa * 100.0 / max(1, len(final))))
    print("带例句: {0} ({1:.1f}%)".format(with_ex, with_ex * 100.0 / max(1, len(final))))

    for sample in ("trash", "cancel", "address"):
        print("\n--- {0} ---".format(sample))
        print(json.dumps(final.get(sample, {"(not found)": True}),
                         ensure_ascii=False, indent=2))


if __name__ == "__main__":
    sys.exit(main() or 0)
